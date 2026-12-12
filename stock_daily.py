#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
观澜量化终端 · 盘前预测与盘后复盘核心脚本（策略/选股/复盘精简版）
- 专注 7 维因子打分、6 策略共振筛选、单票风控信号与盘后复盘归档
- 全市场情绪历史与连板梯队由 sentiment_history.json（由回填脚本维护）提供，本脚本不重复全市场扫盘或覆盖历史情绪
"""

import json
import math
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests

TZ_CN = ZoneInfo("Asia/Shanghai")
STOCK_DIR = Path("stock")
HISTORY_DIR = STOCK_DIR / "history"
VERIFICATIONS_DIR = STOCK_DIR / "verifications"

TODAY_FILE = STOCK_DIR / "today.json"
REVIEW_FILE = STOCK_DIR / "review.json"
TRACKER_FILE = STOCK_DIR / "tracker.json"
SENTIMENT_HIST_FILE = STOCK_DIR / "sentiment_history.json"
POOL_FILE = STOCK_DIR / "pool.json"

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

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"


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
    return "pre" if now_cn().hour < 12 else "post"


def resolve_trade_date(indices: Dict[str, Any]) -> str:
    for idx in indices.values():
        d = str(idx.get("trade_date") or "").strip()
        if len(d) == 10 and d[4] == "-" and d[7] == "-":
            return d
    return now_cn().strftime("%Y-%m-%d")


def _to_sym(code: str) -> str:
    c = str(code or "").strip()
    if c.startswith(("6", "5", "9")):
        return f"sh{c}"
    if c.startswith(("8", "4", "92")):
        return f"bj{c}"
    return f"sz{c}"


def fetch_tencent_quotes(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """通过腾讯行情接口批量抓取指数或个股实时/收盘报价。"""
    result: Dict[str, Dict[str, Any]] = {}
    if not symbols:
        return result

    batch_size = 60
    for i in range(0, len(symbols), batch_size):
        chunk = symbols[i : i + batch_size]
        url = f"https://qt.gtimg.cn/q={','.join(chunk)}"
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=12)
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
                t_date = (
                    f"{ts_raw[:4]}-{ts_raw[4:6]}-{ts_raw[6:8]}"
                    if len(ts_raw) >= 8 and ts_raw[:8].isdigit()
                    else ""
                )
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


def load_universe() -> List[Dict[str, str]]:
    pool_raw = load_json(POOL_FILE, None)
    items: List[Dict[str, str]] = []
    if isinstance(pool_raw, list):
        for x in pool_raw:
            if isinstance(x, dict) and x.get("code"):
                items.append({"code": str(x["code"]).strip().zfill(6), "name": str(x.get("name") or "").strip()})
    elif isinstance(pool_raw, dict) and isinstance(pool_raw.get("stocks"), list):
        for x in pool_raw["stocks"]:
            if isinstance(x, dict) and x.get("code"):
                items.append({"code": str(x["code"]).strip().zfill(6), "name": str(x.get("name") or "").strip()})
    return items if items else SEED_POOL


def score_candidates(
    universe: List[Dict[str, str]],
    weights: Dict[str, float],
    min_amount_yi: float,
    top_n: int,
) -> Tuple[List[Dict[str, Any]], Dict[str, int], Dict[str, Dict[str, Any]]]:
    """基于观察股票池实时盘口进行 7 维因子评分与 6 策略共振筛选。"""
    syms = [_to_sym(u["code"]) for u in universe]
    quotes = fetch_tencent_quotes(syms)

    summary = {s: 0 for s in STRATEGY_NAMES}
    scored: List[Dict[str, Any]] = []
    quote_by_code: Dict[str, Dict[str, Any]] = {}

    for u in universe:
        code = u["code"]
        sym = _to_sym(code)
        q = quotes.get(sym)
        if not q or q["price"] <= 0:
            continue
        name = q["name"] or u["name"] or code
        if "ST" in name.upper():
            continue

        price = q["price"]
        prev_c = q["prev_close"] or price
        open_p = q["open"] or price
        high_p = q["high"] or price
        low_p = q["low"] or price
        chg = q["chg_pct"]
        amt_yi = q["amount_yi"]

        quote_by_code[code] = {
            "code": code,
            "name": name,
            "price": price,
            "chg_pct": chg,
            "amount_yi": amt_yi,
        }

        if amt_yi < min_amount_yi or not (-4.0 <= chg <= 8.5):
            continue

        f_chg = max(4.0, min(16.0, 12.0 + (2.5 - abs(chg - 1.8)) * 1.4))
        f_amt = max(5.0, min(15.0, 8.0 + min(7.0, math.log10(max(0.5, amt_yi)) * 3.8)))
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
                "code": code,
                "name": name,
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
    return selected, summary, quote_by_code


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


def get_latest_sentiment_day(trade_date: str) -> Optional[Dict[str, Any]]:
    """从 sentiment_history.json 读取指定或最近交易日情绪摘要（只读，不覆盖）。"""
    hist = load_json(SENTIMENT_HIST_FILE, [])
    if not isinstance(hist, list) or not hist:
        return None
    valid = [x for x in hist if isinstance(x, dict) and x.get("date")]
    if not valid:
        return None
    valid.sort(key=lambda x: str(x["date"]))
    exact = [x for x in valid if str(x["date"]) == trade_date]
    return exact[-1] if exact else valid[-1]


def main() -> None:
    run_mode = resolve_run_mode()
    ts = now_cn().strftime("%Y-%m-%d %H:%M:%S")
    session_label = "盘前" if run_mode == "pre" else "盘后"

    min_amount_raw = to_float(os.environ.get("MIN_AMOUNT"), 0.8) or 0.8
    min_amount_yi = min_amount_raw / 1e8 if min_amount_raw > 10000 else min_amount_raw
    target_bullish = int(to_float(os.environ.get("TARGET_BULLISH"), 12) or 12)

    indices = fetch_indices()
    trade_date = resolve_trade_date(indices)

    prev_today = load_json(TODAY_FILE, {})
    prev_review = load_json(REVIEW_FILE, {})
    weights = prev_today.get("weights") if isinstance(prev_today.get("weights"), dict) else dict(DEFAULT_WEIGHTS)

    universe = load_universe()
    items, cand_summary, quote_by_code = score_candidates(universe, weights, min_amount_yi, target_bullish)
    single_shot = build_single_shot_signal(items)

    sent_rec = get_latest_sentiment_day(trade_date)
    up_ratio_val = to_float(sent_rec.get("up_ratio_pct")) if sent_rec else None
    regime_mode = (
        "offensive"
        if (up_ratio_val is not None and up_ratio_val >= 62)
        else ("defensive" if (up_ratio_val is not None and up_ratio_val < 38) else "neutral")
    )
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
        "model": "6策略实测盘口量化引擎（策略/选股/复盘精简版）",
        "market_regime": {
            "label": regime_label,
            "mode": regime_mode,
            "target_count": 3 if regime_mode == "defensive" else 5,
            "max_position": "1.0%" if regime_mode == "defensive" else "1.5%",
            "summary": "基于实测盘口与多策略共振筛选，跌破失效价严格止损。",
            "note": "全市场情绪与连板梯队由 sentiment_history.json 统一维护。",
            "snapshot_at": ts,
        },
        "indices": indices,
        "weights": weights,
        "all_candidates_summary": cand_summary,
        "items": items,
        "single_shot_signal": single_shot,
    }
    save_json(TODAY_FILE, today_payload)

    if run_mode == "post":
        base_items = (
            prev_today.get("items")
            if (prev_today.get("date") == trade_date and isinstance(prev_today.get("items"), list) and prev_today.get("items"))
            else (prev_review.get("items") if isinstance(prev_review.get("items"), list) else items)
        )
        review_items: List[Dict[str, Any]] = []
        win_cnt = 0
        rets: List[float] = []

        for it in base_items:
            code = str(it.get("code") or "").strip().zfill(6)
            entry_p = to_float(it.get("price"), 0.0) or 0.0
            stop_p = to_float(it.get("stop_price"), 0.0) or 0.0
            q_now = quote_by_code.get(code)
            close_p = q_now["price"] if q_now else (to_float(it.get("close_price"), entry_p) or entry_p)
            chg_pct = (
                round((close_p - entry_p) / entry_p * 100.0, 2)
                if (entry_p > 0 and q_now)
                else (to_float(it.get("change_pct"), 0.0) or 0.0)
            )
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
                    "entry_date": it.get("entry_date") or trade_date,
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
            "evolve_summary": "盘后策略池实测复盘完成，保持高分门槛与止损纪律",
            "items": review_items,
        }
        save_json(REVIEW_FILE, review_payload)
        save_json(HISTORY_DIR / f"{trade_date}.json", today_payload)
        save_json(VERIFICATIONS_DIR / f"{trade_date}.json", review_payload)

    print(f"[ok] {session_label}策略与复盘生成完成: date={trade_date}, items={len(items)}")


if __name__ == "__main__":
    main()
