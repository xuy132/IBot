#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘前预测今日 + 当日复盘 + 策略因子自适应进化（支持每日盘后落盘行情，任务流优先直读本地文件）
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
from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = BASE_DIR / "stock"
POOL_FILE = STOCK_DIR / "pool.json"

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
    or "llama-3.1-8b-instant,llama-3.3-70b-versatile"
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
    "chg_zone": 1.0,       # 前日涨跌幅区间承接权重
    "amount": 1.0,         # 成交额流动性权重
    "valuation": 1.0,      # PE/PB 估值安全垫权重
    "ma_trend": 1.0,       # 均线多头与5日动量权重
    "overnight_gap": 1.0,  # 隔夜跳空因子权重（今开 vs 昨收）
    "intraday_hold": 1.0,  # 日内承接强度权重（收盘在日内振幅位置）
}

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
    for d in [MARKET_DIR, PRED_LATEST, PRED_ARCHIVE, VERI_ARCHIVE, LEARN_ARCHIVE, STATS_DIR, HIST_CACHE_DIR]:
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


def load_json_safe(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        log(f"读取 JSON 失败 ({path}): {e}")
        return None


def _safe_float(val, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        f = float(val)
        return f if f == f else default
    except Exception:
        return default


# ================= 动态权重读写与策略进化 =================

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
    """
    盘后根据当日上涨组 vs 未涨组的因子表现差，自动微调次日因子权重
    """
    current_data = load_json_safe(WEIGHTS_FILE) or {}
    weights = load_strategy_weights()
    history = current_data.get("history") or []

    # 避免同一天重复运行盘后脚本导致权重被多次叠加修改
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
        if _safe_float(r.get("close_price")) <= 0:
            continue
        f_scores = factor_map.get(r["code"])
        if not f_scores:
            continue
        target = win_factors if r["hit"] else lose_factors
        for k in DEFAULT_WEIGHTS:
            if k in f_scores:
                target[k].append(_safe_float(f_scores[k]))

    if not any(win_factors.values()) or not any(lose_factors.values()):
        summary = "今日缺少有效正负对照样本，因子权重维持不变。"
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


# ================= 数据落盘与读取 =================

def save_prediction_bundle(today: str, today_md: str, today_meta: dict, full_md: str, full_meta: dict):
    arch = archive_dir(PRED_ARCHIVE, today)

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
    try:
        clean_df.to_parquet(SPOT_LATEST_PARQUET, index=False)
        clean_df.to_parquet(SPOT_CACHE, index=False)
        log(f"已落盘最新全市场行情: {SPOT_LATEST_PARQUET}（{len(clean_df)} 条）")
    except Exception as e:
        log(f"落盘 parquet 失败，改写 json: {e}")
    try:
        payload = {
            "date": snap_date,
            "saved_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
            "count": len(clean_df),
            "rows": clean_df.to_dict(orient="records"),
        }
        write_json(SPOT_LATEST_JSON, payload)
    except Exception as je:
        log(f"落盘行情 JSON 失败（忽略）: {je}")


def load_local_spot_snapshot() -> pd.DataFrame | None:
    if SPOT_LATEST_PARQUET.exists():
        try:
            df = pd.read_parquet(SPOT_LATEST_PARQUET)
            if df is not None and len(df) > 2000:
                log(f"直接读取本地行情快照: {SPOT_LATEST_PARQUET}（{len(df)} 条）")
                return _normalize_df(df)
        except Exception as e:
            log(f"读取本地 parquet 快照失败: {e}")

    data = load_json_safe(SPOT_LATEST_JSON)
    if data:
        rows = data.get("rows") or []
        if len(rows) > 2000:
            log(f"直接读取本地行情 JSON 快照: {SPOT_LATEST_JSON}（{len(rows)} 条）")
            return _normalize_df(pd.DataFrame(rows))

    if SPOT_CACHE.exists():
        try:
            df = pd.read_parquet(SPOT_CACHE)
            if df is not None and len(df) > 2000:
                log(f"读取缓存行情: {SPOT_CACHE}（{len(df)} 条）")
                return _normalize_df(df)
        except Exception:
            pass
    return None


def get_spot_df(prefer_local: bool = False, save_after_fetch: bool = False) -> pd.DataFrame | None:
    if prefer_local:
        local_df = load_local_spot_snapshot()
        if local_df is not None:
            return local_df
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
                    log(f"{name}原始列名: {list(raw_df.columns)}")
                    df = _normalize_df(raw_df)
                    non_zero = int((df["最新价"].apply(_safe_float) > 0).sum()) if "最新价" in df.columns else 0
                    log(f"{name}成功 {len(df)} 条（有效最新价 > 0 共 {non_zero} 条）")
                    if non_zero > 0:
                        if save_after_fetch:
                            save_spot_snapshot(df)
                        else:
                            try:
                                df.to_parquet(SPOT_CACHE)
                            except Exception:
                                pass
                        return df
                    log(f"{name}返回数据但有效最新价为 0，尝试下一接口/重试")
            except Exception as e:
                err = str(e)
                errors.append(f"{name}-{attempt + 1}: {err}")
                log(f"{name}失败: {err}")
                time.sleep(20 if ("限流" in err or "断开" in err) else 3 + attempt * 2)

    local_df = load_local_spot_snapshot()
    if local_df is not None:
        return local_df

    log("行情全部失败: " + " | ".join(errors))
    return None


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
                    "source": f"AlphaSift·{ALPHASIFT_STRATEGY}",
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


# ================= 6 维动态因子打分 =================

def score_bullish_candidate(
    code: str,
    name: str,
    row: dict,
    today_str: str,
    weights: dict | None = None,
) -> tuple[float, str, dict]:
    w = weights or load_strategy_weights()

    chg = _safe_float(row.get("涨跌幅"))
    amount = _safe_float(row.get("成交额"))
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
    }
    reasons = []

    # 1. 前日涨跌幅区间
    if 1.5 <= chg <= 6.0:
        raw_factors["chg_zone"] = 24.0 - abs(chg - 3.5) * 2.0
        reasons.append(f"前日承接+{chg:.1f}%")
    elif 0.5 <= chg < 1.5:
        raw_factors["chg_zone"] = 15.0 + chg * 4.0
        reasons.append(f"前日微涨+{chg:.1f}%")
    elif 6.0 < chg <= 8.5:
        raw_factors["chg_zone"] = 10.0 - (chg - 6.0) * 3.0
        reasons.append(f"前日偏强+{chg:.1f}%")
    elif chg > 9.2:
        raw_factors["chg_zone"] = -18.0
        reasons.append("前日涨停追高风险")
    elif -2.0 <= chg < 0.5:
        raw_factors["chg_zone"] = 8.0 + chg * 2.0
        reasons.append(f"前日震荡{chg:+.1f}%")
    else:
        raw_factors["chg_zone"] = -20.0
        reasons.append(f"前日走弱{chg:+.1f}%")

    # 2. 隔夜跳空因子（今开 vs 昨收）
    if prev_c > 0 and open_p > 0:
        gap_pct = (open_p - prev_c) / prev_c * 100.0
        intraday_pct = (last_p - open_p) / open_p * 100.0 if last_p > 0 else 0.0
        if 0.3 <= gap_pct <= 2.5 and intraday_pct >= -0.5:
            raw_factors["overnight_gap"] = 8.0
            reasons.append(f"温和跳空+{gap_pct:.1f}%")
        elif gap_pct > 4.0 and intraday_pct < -1.5:
            raw_factors["overnight_gap"] = -10.0
            reasons.append("高开低走诱多")
        elif -2.0 <= gap_pct < 0.0 and intraday_pct > 1.5:
            raw_factors["overnight_gap"] = 9.0
            reasons.append("低开高走弱转强")

    # 3. 日内承接强度（收盘价在当日振幅中的相对位置）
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

    # 4. 流动性成交额
    amt_yi = amount / 1e8
    if amt_yi >= 2.0:
        raw_factors["amount"] = min(18.0, 10.0 + (amt_yi ** 0.3) * 2.5)
        reasons.append(f"成交{amt_yi:.1f}亿")
    elif amt_yi >= 0.8:
        raw_factors["amount"] = 6.0 + (amt_yi - 0.8) * 3.0
        reasons.append(f"成交{amt_yi:.1f}亿")
    else:
        raw_factors["amount"] = -15.0

    # 5. 估值安全垫
    val_s = 0.0
    if 0 < pe <= 35:
        val_s += 5.0
    elif pe < 0 or pe > 180:
        val_s -= 8.0
    if 0 < pb <= 5.0:
        val_s += 3.0
    raw_factors["valuation"] = val_s

    # 6. 均线多头与5日动量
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
            ma_s -= 10.0
            reasons.append("跌破20日线")

        if 1.5 <= chg_5d <= 12.0:
            ma_s += 7.0
            reasons.append(f"5日+{chg_5d:.1f}%")
        elif chg_5d > 22.0:
            ma_s -= 10.0
            reasons.append("5日涨幅偏大")

        if -7.0 <= dd_20d <= 0.0:
            ma_s += 6.0
        elif dd_20d < -15.0:
            ma_s -= 6.0

    raw_factors["ma_trend"] = round(ma_s, 2)

    weighted_total = 30.0 + sum(
        raw_factors[k] * _safe_float(w.get(k), 1.0) for k in raw_factors
    )
    return round(weighted_total, 2), " / ".join(reasons), raw_factors


def build_local_candidates(df: pd.DataFrame | None, top_n: int = QUANT_TOP_N, today_str: str = "") -> list[dict]:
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
        zone_bonus = 20.0 if 1.5 <= chg <= 6.0 else (10.0 if -1.0 <= chg < 1.5 else -15.0)
        return zone_bonus + min(25.0, ((max(amt, 0.0) / 1e8) ** 0.4) * 5.0)

    sub["_pre"] = sub.apply(quick_pre_rank, axis=1)
    sub = sub.sort_values("_pre", ascending=False).head(max(top_n, HIST_SCORE_TOP_N))

    weights = load_strategy_weights()
    scored = []
    for idx, (_, r) in enumerate(sub.iterrows()):
        code = str(r["代码"]).zfill(6)
        name = str(r.get("名称", ""))
        if idx < HIST_SCORE_TOP_N:
            s, info, f_scores = score_bullish_candidate(code, name, r.to_dict(), today_str, weights)
            time.sleep(0.05)
        else:
            s = round(_safe_float(r.get("_pre")) + 35.0, 2)
            info = "流动性与承接初筛"
            f_scores = {}
        scored.append(
            {
                "code": code,
                "name": name,
                "source": "顺势承接精选",
                "q_score": s,
                "trend_info": info,
                "factor_scores": f_scores,
            }
        )

    scored.sort(key=lambda x: x["q_score"], reverse=True)
    return scored[:top_n]


# ================= LLM 盘前二次过滤 =================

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
                {"role": "system", "content": "你是谨慎的A股短线研究助手，只挑高确定性标的，严格按格式输出。"},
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


def analyze_one(data: dict, q_score: float = 0, trend_info: str = "", evolve_hint: str = "") -> str:
    prompt = f"""盘前研究：判断该股「今日」相对更容易上涨的概率与风险。
股票：{data['名称']}（{data['代码']}）
参考价：{data['最新价']}  前日涨跌幅：{data['涨跌幅']}%  成交额：{data.get('成交额', 0):.0f}
综合得分：{q_score}  特征：{trend_info}
近期策略进化提示：{evolve_hint or '正常运行'}

严格格式：
【今日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 3% / 5%
【信心】高 / 中 / 低
【核心理由】1-2句话
【主要风险】1-2点
"""
    return call_llm(prompt)


def parse_fields(text: str) -> dict:
    result = {"judgment": "看涨", "buyable": "可考虑", "position": "3%", "confidence": "中"}
    if not text or "【分析失败】" in text:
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
            for p in ("5%", "3%", "0%"):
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
    return result


def conf_score(c: str) -> int:
    return {"高": 3, "中": 2, "低": 1}.get(c, 1)


# ================= 盘前预测主流程 =================

def run_premarket():
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    LLM_OK = LLM_FAIL = 0
    LLM_FIRST_ERROR = ""
    ensure_dirs()

    watch = load_watch_pool()
    df = get_spot_df(prefer_local=True, save_after_fetch=False)
    today = today_bj_str()
    weights = load_strategy_weights()
    evolve_hint = (load_json_safe(WEIGHTS_FILE) or {}).get("last_summary", "")

    candidates = try_alphasift_candidates(QUANT_TOP_N)
    if not candidates:
        candidates = build_local_candidates(df, QUANT_TOP_N, today)

    seen = {c["code"] for c in candidates}
    for item in watch:
        code = str(item.get("code", "")).zfill(6)
        if code and code not in seen:
            row = extract_row(df, code)
            s, info, f_scores = score_bullish_candidate(code, item.get("name", code), row or {}, today, weights)
            candidates.append(
                {
                    "code": code,
                    "name": item.get("name", code),
                    "source": "跟踪池",
                    "q_score": s,
                    "trend_info": info,
                    "factor_scores": f_scores,
                }
            )
            seen.add(code)

    log(f"[盘前] 候选 {len(candidates)} 只，精选目标 {TARGET_BULLISH} 只")

    full_lines = [
        f"# 今日完整分析 {today}",
        "",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
        "",
        DISCLAIMER,
        "",
        "---",
        "",
    ]

    all_items, bullish_list = [], []
    llm_limit = min(len(candidates), max(TARGET_BULLISH, 16))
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
            analysis = analyze_one(data, q_score, trend_info, evolve_hint)
            llm_used = "【分析失败】" not in analysis
            if not llm_used:
                analysis = (
                    f"【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】3%\n【信心】中\n"
                    f"【核心理由】{trend_info}，综合得分 {q_score}。\n"
                    f"【主要风险】短线波动风险，严格控制仓位。"
                )
            time.sleep(0.2)
        else:
            analysis = (
                f"【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】3%\n【信心】中\n"
                f"【核心理由】{trend_info}，综合得分 {q_score}。\n"
                f"【主要风险】短线波动风险，注意大盘情绪与量能。"
            )
            llm_used = False

        fields = parse_fields(analysis)
        full_lines.append(
            f"## {data['名称']}（{data['代码']}）\n\n"
            f"- 来源：{source} 得分：{q_score} 特征：{trend_info}\n"
            f"- 参考价：{data['最新价']} 前日涨跌幅：{data['涨跌幅']}%\n\n"
            f"{analysis}\n\n---\n"
        )

        rec = {
            "code": data["代码"],
            "name": data["名称"],
            "source": source,
            "q_score": q_score,
            "trend_info": trend_info,
            "factor_scores": item.get("factor_scores") or {},
            "price": data["最新价"],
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
            1 if x["buyable"] == "可考虑" else 0,
            conf_score(x["confidence"]),
            x.get("q_score", 0.0),
        ),
        reverse=True,
    )
    bullish_pool = bullish_list[:TARGET_BULLISH]

    if len(bullish_pool) < TARGET_BULLISH:
        already = {x["code"] for x in bullish_pool}
        for rec in sorted([x for x in all_items if _safe_float(x.get("price")) > 0], key=lambda x: _safe_float(x.get("q_score")), reverse=True):
            if rec["code"] not in already:
                bullish_pool.append(rec)
                already.add(rec["code"])
            if len(bullish_pool) >= TARGET_BULLISH:
                break

    llm_selected = sum(1 for x in bullish_pool if x.get("llm"))
    today_lines = [
        f"# 今日上涨推荐股 {today}",
        "",
        f"共 {len(bullish_pool)} 只（目标 {TARGET_BULLISH}）",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间 · 盘前",
        f"模型：{ACTIVE_MODEL or '顺势承接量化'}",
        "",
        DISCLAIMER,
        "",
        "| 序号 | 代码 | 名称 | 来源 | 参考价 | 仓位 | 信心 | 得分 |",
        "|------|------|------|------|--------|------|------|------|",
    ]
    for idx, b in enumerate(bullish_pool, 1):
        today_lines.append(
            f"| {idx} | {b['code']} | {b['name']} | {b['source']} | {b['price']} | "
            f"{b['position']} | {b['confidence']} | {b.get('q_score', 0)} |"
        )
    today_lines.append("")
    for b in bullish_pool:
        today_lines.append(f"## {b['name']}（{b['code']}）\n\n来源：{b['source']}\n\n{b['analysis']}\n\n---\n")

    updated_str = now_bj().strftime("%Y-%m-%d %H:%M:%S")
    today_meta = {
        "date": today,
        "updated_at": updated_str,
        "model": ACTIVE_MODEL or "顺势承接量化",
        "count": len(bullish_pool),
        "llm_ok": llm_selected,
        "weights": weights,
        "items": bullish_pool,
    }
    full_meta = {
        "date": today,
        "updated_at": updated_str,
        "model": ACTIVE_MODEL or "顺势承接量化",
        "count": len(all_items),
        "weights": weights,
        "items": all_items,
    }
    save_prediction_bundle(today, "\n".join(today_lines), today_meta, "\n".join(full_lines), full_meta)
    log(f"[盘前完成] {today} 推荐 {len(bullish_pool)} 只")


# ================= 盘后复盘与累计绩效统计 =================

def _load_target_prediction(today: str) -> tuple[str, dict | None]:
    today_file = PRED_LATEST / "today.json"
    pred_data = load_json_safe(today_file)
    if pred_data and pred_data.get("date") == today and pred_data.get("items"):
        return today, pred_data

    arch_files = sorted(PRED_ARCHIVE.glob("*/*/*/today.json"), reverse=True)
    for p in arch_files:
        d = load_json_safe(p)
        if d and d.get("items"):
            return str(d.get("date") or today), d

    if pred_data and pred_data.get("items"):
        return str(pred_data.get("date") or today), pred_data
    return today, None


def update_cumulative_stats(today: str, rows_out: list[dict], correct: int, total: int, winrate: float) -> str:
    """
    追加记录每日等权组合收益率，计算累计净值、盈亏比（Payoff Ratio）与最大回撤
    """
    valid_rows = [r for r in rows_out if _safe_float(r.get("close_price")) > 0]
    daily_ret = (
        round(sum(_safe_float(r["change_pct"]) for r in valid_rows) / len(valid_rows), 3)
        if valid_rows
        else 0.0
    )

    store = load_json_safe(DAILY_RETURNS_FILE) or {"records": []}
    records = [rec for rec in (store.get("records") or []) if rec.get("date") != today]
    records.append(
        {
            "date": today,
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
        r = _safe_float(rec.get("daily_ret_pct"))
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

    write_json(
        DAILY_RETURNS_FILE,
        {
            "updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
            "cum_ret_pct": cum_ret_pct,
            "max_drawdown_pct": round(max_dd, 2),
            "payoff_ratio": payoff_ratio,
            "overall_winrate": overall_winrate,
            "records": records[-250:],
        },
    )

    stats_md = (
        f"# 累计策略绩效统计\n\n"
        f"- **统计周期**：共 {len(records)} 个交易日（截至 {today}）\n"
        f"- **当日等权收益**：{daily_ret:+.2f}%（命中 {correct}/{total}，胜率 {winrate}%）\n"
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
    df = get_spot_df(prefer_local=False, save_after_fetch=True)

    pred_date, pred_data = _load_target_prediction(today)
    items = (pred_data or {}).get("items") or []

    rows_out = []
    correct = 0
    for it in items:
        code = str(it.get("code", "")).zfill(6)
        name = str(it.get("name", code))
        ref_price = _safe_float(it.get("price"))
        spot_row = extract_row(df, code)

        close_price = _safe_float(spot_row.get("最新价")) if spot_row else 0.0
        prev_close = _safe_float(spot_row.get("昨收")) if spot_row else 0.0
        log(f"[复盘抽样] {code} {name} -> spot_row={spot_row is not None}, close={close_price}, ref={ref_price}")

        if ref_price > 0 and close_price > 0:
            pct = round(((close_price - ref_price) / ref_price) * 100.0, 3)
            hit = pct > 0
        else:
            pct = 0.0
            hit = False

        if hit:
            correct += 1

        rows_out.append(
            {
                "pred_date": pred_date,
                "review_date": today,
                "code": code,
                "name": name,
                "ref_price": ref_price,
                "prev_close": prev_close if prev_close > 0 else ref_price,
                "close_price": close_price,
                "change_pct": pct,
                "hit": hit,
                "actual": "上涨" if hit else "未涨",
            }
        )

    total = len(rows_out)
    valid_close_count = sum(1 for r in rows_out if _safe_float(r.get("close_price")) > 0)
    if total > 0 and valid_close_count == 0:
        log(f"[盘后告警] {today} 共 {total} 只标的收盘价均为 0，跳过覆盖复盘文件以保留历史数据")
        return

    winrate = round((correct / total) * 100.0, 1) if total > 0 else 0.0

    md_lines = [
        f"# 收盘复盘验证 {today}",
        "",
        f"预测日期：{pred_date} · 复盘时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
        f"命中统计：{correct}/{total}（胜率 {winrate}%）",
        "",
        DISCLAIMER,
        "",
        "| 代码 | 名称 | 早盘参考 | 收盘价 | 实际涨跌 | 结果 |",
        "|------|------|----------|--------|----------|------|",
    ]
    for r in rows_out:
        sign = "+" if r["change_pct"] > 0 else ""
        md_lines.append(
            f"| {r['code']} | {r['name']} | {r['ref_price']} | {r['close_price']} | "
            f"{sign}{r['change_pct']}% | {'✓ 上涨' if r['hit'] else '✗ 未涨'} |"
        )
    md_text = "\n".join(md_lines) + "\n"

    # 自动进化因子权重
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
        "total": total,
        "correct": correct,
        "winrate": winrate,
        "evolve_summary": evolve_summary,
        "weights": new_weights,
        "items": rows_out,
    }

    write_text(VERI_LATEST, md_text)
    write_json(VERI_LATEST_JSON, review_payload)
    rev_arch = archive_dir(VERI_ARCHIVE, today)
    write_text(rev_arch / "review.md", md_text)
    write_json(rev_arch / "review.json", review_payload)

    write_text(LEARN_LATEST, learn_md)
    learn_arch = archive_dir(LEARN_ARCHIVE, today)
    write_text(learn_arch / "learning.md", learn_md)

    update_cumulative_stats(today, rows_out, correct, total, winrate)
    log(f"[盘后完成] {today} 复盘 {correct}/{total}（{winrate}%） | {evolve_summary}")


def main():
    mode = (os.getenv("RUN_MODE") or "auto").strip().lower()
    hour = now_bj().hour
    if mode == "pre" or (mode == "auto" and hour < 12):
        run_premarket()
    else:
        run_review()


if __name__ == "__main__":
    main()
