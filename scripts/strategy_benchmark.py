#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/strategy_benchmark.py
阶段 1 核心脚本：按近 60 个交易日滚动窗口，统计各选股策略在 T+1 / T+5 / T+10
窗口下的平均收益、超额收益、胜率与逐日收益走势序列，输出至 stock/strategy_perf.json。

排序口径（赢多亏少第一，胜率辅助验证）：
1. 有效样本达标（>= MIN_EVALUATED_SAMPLES）的策略优先排在前面，避免偶发小样本霸榜；
2. 第一排序键：超额收益（无同期指数基准时回退为平均收益），体现“赢多亏少”；
3. 第二排序键：胜率（win_rate_pct），检验收益稳定性；
4. 第三排序键：绝对平均收益（avg_return_pct）。
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# 仓库根目录与数据路径
REPO_ROOT = Path(__file__).resolve().parent.parent
STOCK_DIR = REPO_ROOT / "stock"
HISTORY_DIR = STOCK_DIR / "history"
SENTIMENT_FILE = STOCK_DIR / "sentiment_history.json"
TODAY_FILE = STOCK_DIR / "today.json"
OUTPUT_FILE = STOCK_DIR / "strategy_perf.json"

# 滚动评估周期：近 60 个交易日（约一个季度，过滤短期噪音且紧跟当前市场风格）
ROLLING_DAYS = 60

# 默认评估窗口（默认主看 T+5，兼顾 T+1 短线与 T+10 波段）
HORIZONS = [1, 5, 10]
DEFAULT_HORIZON = "T+5"

# 防止仅 1~2 笔偶然样本直接霸榜的最小有效样本门槛
MIN_EVALUATED_SAMPLES = 3

# 默认关注的 6+1 策略名称映射（兼容不同命名写法）
DEFAULT_STRATEGIES = [
    "顺势承接",
    "均衡多因子",
    "资金热度",
    "放量突破",
    "缩量回踩",
    "稳健价值",
]


def normalize_code(raw_code: Any) -> str:
    """提取标准 6 位 A 股代码，如 'sh.600519' / '600519.SH' -> '600519'。"""
    if raw_code is None:
        return ""
    s = str(raw_code).strip()
    m = re.search(r"(\d{6})", s)
    return m.group(1) if m else s


def to_float(val: Any) -> Optional[float]:
    """安全转换为有限浮点数，无效或 NaN/Inf 返回 None。"""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        num = float(val)
        return num if math.isfinite(num) else None
    s = str(val).strip().replace("%", "").replace(",", "")
    if not s or s in {"--", "None", "null", "nan", "NaN"}:
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def extract_date_str(filename: str) -> Optional[str]:
    """从文件名中提取 YYYY-MM-DD 日期字符串。"""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})\.json$", filename)
    return m.group(1) if m else None


def extract_price(item: Dict[str, Any]) -> Optional[float]:
    """从快照个股记录中兼容提取参考价/收盘价。"""
    candidate_keys = [
        "price",
        "close",
        "current_price",
        "last_price",
        "ref_price",
        "open_price",
        "open",
    ]
    for k in candidate_keys:
        if k in item:
            p = to_float(item.get(k))
            if p is not None and p > 0:
                return p
    return None


def extract_strategies(item: Dict[str, Any]) -> List[str]:
    """提取单只标的命中的策略列表，兼容单字符串、逗号/斜杠分隔串或列表。"""
    found: List[str] = []
    keys = [
        "strategies",
        "hit_strategies",
        "matched_strategies",
        "strategy",
        "main_strategy",
        "tag",
    ]
    for k in keys:
        val = item.get(k)
        if isinstance(val, list):
            for entry in val:
                name = str(entry).strip()
                if name:
                    found.append(name)
        elif isinstance(val, str) and val.strip():
            parts = re.split(r"[,/|、+]+", val.strip())
            for p in parts:
                name = p.strip()
                if name:
                    found.append(name)

    uniq: List[str] = []
    seen = set()
    for name in found:
        if name not in seen:
            seen.add(name)
            uniq.append(name)
    return uniq


def extract_picks(payload: Any) -> List[Dict[str, Any]]:
    """从单日快照 JSON 结构中兼容提取候选/精选标的列表。"""
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if not isinstance(payload, dict):
        return []

    candidate_list_keys = [
        "picks",
        "candidates",
        "selected",
        "精选池",
        "stocks",
        "items",
        "data",
    ]
    merged: List[Dict[str, Any]] = []
    seen_codes = set()

    for key in candidate_list_keys:
        arr = payload.get(key)
        if isinstance(arr, list):
            for row in arr:
                if isinstance(row, dict):
                    code = normalize_code(row.get("code") or row.get("symbol") or row.get("ts_code"))
                    dedup_key = f"{code}:{id(row)}" if not code else code
                    if dedup_key not in seen_codes:
                        seen_codes.add(dedup_key)
                        merged.append(row)
            if merged:
                return merged

    strategies_block = payload.get("by_strategy") or payload.get("strategy_picks")
    if isinstance(strategies_block, dict):
        for strat_name, arr in strategies_block.items():
            if isinstance(arr, list):
                for row in arr:
                    if isinstance(row, dict):
                        copied = dict(row)
                        if not copied.get("strategy"):
                            copied["strategy"] = strat_name
                        merged.append(copied)
    return merged


def load_benchmark_series() -> Dict[str, float]:
    """
    从 sentiment_history.json 提取各交易日基准指数点位（优先上证指数，其次中证1000），
    返回 { "YYYY-MM-DD": index_value }。
    """
    bench_map: Dict[str, float] = {}

    if SENTIMENT_FILE.exists():
        try:
            raw = json.loads(SENTIMENT_FILE.read_text(encoding="utf-8"))
            records = raw if isinstance(raw, list) else raw.get("history") or raw.get("data") or []
            if isinstance(records, dict):
                records = [{"date": k, **(v if isinstance(v, dict) else {})} for k, v in records.items()]
            for rec in records:
                if not isinstance(rec, dict):
                    continue
                d = str(rec.get("date") or rec.get("trade_date") or "")[:10]
                if not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
                    continue
                for key in ["sh_index", "上证指数", "index_sh", "sse_close", "zz1000", "中证1000"]:
                    val = to_float(rec.get(key))
                    if val is not None and val > 0:
                        bench_map[d] = val
                        break
        except Exception as exc:
            print(f"[WARN] 读取 sentiment_history.json 基准失败: {exc}")

    return bench_map


def load_history_snapshots(rolling_days: int = ROLLING_DAYS) -> List[Tuple[str, List[Dict[str, Any]], Dict[str, float]]]:
    """
    加载 stock/history/ 下最近 rolling_days 个交易日的 YYYY-MM-DD.json 快照，按日期升序返回：
    [ (date_str, picks_list, {code: price}), ... ]
    """
    if not HISTORY_DIR.exists():
        return []

    files = sorted(HISTORY_DIR.glob("*.json"))
    snapshots: List[Tuple[str, List[Dict[str, Any]], Dict[str, float]]] = []

    for fp in files:
        d_str = extract_date_str(fp.name)
        if not d_str:
            continue
        try:
            payload = json.loads(fp.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[WARN] 解析快照 {fp.name} 失败: {exc}")
            continue

        picks = extract_picks(payload)
        price_map: Dict[str, float] = {}
        for row in picks:
            code = normalize_code(row.get("code") or row.get("symbol") or row.get("ts_code"))
            price = extract_price(row)
            if code and price is not None and price > 0:
                price_map[code] = price

        snapshots.append((d_str, picks, price_map))

    snapshots.sort(key=lambda x: x[0])
    if rolling_days > 0 and len(snapshots) > rolling_days:
        snapshots = snapshots[-rolling_days:]
    return snapshots


def build_benchmark_perf(snapshots: List[Tuple[str, List[Dict[str, Any]], Dict[str, float]]]) -> Dict[str, Any]:
    """计算近 60 个交易日内各策略在 T+1 / T+5 / T+10 窗口的统计指标与逐日收益曲线。"""
    dates = [s[0] for s in snapshots]
    bench_prices = load_benchmark_series()

    discovered_strategies: List[str] = list(DEFAULT_STRATEGIES)
    seen_strats = set(discovered_strategies)
    for _, picks, _ in snapshots:
        for row in picks:
            for s_name in extract_strategies(row):
                if s_name not in seen_strats:
                    seen_strats.add(s_name)
                    discovered_strategies.append(s_name)

    per_horizon_daily: Dict[str, Dict[str, Dict[str, List[float]]]] = {
        f"T+{h}": {s: {} for s in discovered_strategies} for h in HORIZONS
    }
    per_horizon_bench_daily: Dict[str, Dict[str, float]] = {
        f"T+{h}": {} for h in HORIZONS
    }

    for i, (d_str, picks, _) in enumerate(snapshots):
        for h in HORIZONS:
            h_key = f"T+{h}"
            target_idx = i + h
            if target_idx >= len(snapshots):
                continue

            target_date, _, target_price_map = snapshots[target_idx]

            p0_b = bench_prices.get(d_str)
            p1_b = bench_prices.get(target_date)
            if p0_b and p1_b and p0_b > 0:
                b_ret = (p1_b / p0_b - 1.0) * 100.0
                per_horizon_bench_daily[h_key][d_str] = round(b_ret, 4)

            for row in picks:
                code = normalize_code(row.get("code") or row.get("symbol") or row.get("ts_code"))
                entry_price = extract_price(row)
                exit_price = target_price_map.get(code) if code else None
                if not code or entry_price is None or entry_price <= 0 or exit_price is None or exit_price <= 0:
                    continue

                stock_ret = (exit_price / entry_price - 1.0) * 100.0
                strats = extract_strategies(row)
                for s_name in strats:
                    if s_name not in per_horizon_daily[h_key]:
                        per_horizon_daily[h_key][s_name] = {}
                    per_horizon_daily[h_key][s_name].setdefault(d_str, []).append(stock_ret)

    horizons_output: Dict[str, Any] = {}

    for h in HORIZONS:
        h_key = f"T+{h}"
        strat_rows: List[Dict[str, Any]] = []
        series_map: Dict[str, List[Dict[str, Any]]] = {}

        for s_name in discovered_strategies:
            daily_dict = per_horizon_daily[h_key].get(s_name, {})
            all_samples: List[float] = []
            curve_points: List[Dict[str, Any]] = []
            cum_ret = 0.0
            cum_excess = 0.0

            for d_str in sorted(daily_dict.keys()):
                day_rets = daily_dict[d_str]
                if not day_rets:
                    continue
                all_samples.extend(day_rets)
                day_avg = sum(day_rets) / len(day_rets)
                b_day = per_horizon_bench_daily[h_key].get(d_str)
                day_excess = (day_avg - b_day) if b_day is not None else None

                cum_ret += day_avg
                if day_excess is not None:
                    cum_excess += day_excess

                curve_points.append({
                    "date": d_str,
                    "sample_count": len(day_rets),
                    "avg_return_pct": round(day_avg, 2),
                    "excess_return_pct": round(day_excess, 2) if day_excess is not None else None,
                    "cum_return_pct": round(cum_ret, 2),
                    "cum_excess_pct": round(cum_excess, 2) if day_excess is not None else None,
                })

            evaluated_n = len(all_samples)
            if evaluated_n > 0:
                avg_ret = sum(all_samples) / evaluated_n
                win_count = sum(1 for r in all_samples if r > 0)
                win_rate = (win_count / evaluated_n) * 100.0
                gains = [r for r in all_samples if r > 0]
                losses = [abs(r) for r in all_samples if r < 0]
                avg_gain = (sum(gains) / len(gains)) if gains else 0.0
                avg_loss = (sum(losses) / len(losses)) if losses else 0.0
                payoff_ratio = round(avg_gain / avg_loss, 2) if avg_loss > 0 else (99.0 if avg_gain > 0 else None)
            else:
                avg_ret = None
                win_rate = None
                payoff_ratio = None

            bench_vals = [
                per_horizon_bench_daily[h_key][d]
                for d in sorted(daily_dict.keys())
                if d in per_horizon_bench_daily[h_key]
            ]
            bench_avg = (sum(bench_vals) / len(bench_vals)) if bench_vals else None
            excess_avg = (avg_ret - bench_avg) if (avg_ret is not None and bench_avg is not None) else None

            latest_hits = 0
            if snapshots:
                _, latest_picks, _ = snapshots[-1]
                latest_hits = sum(1 for r in latest_picks if s_name in extract_strategies(r))

            strat_rows.append({
                "strategy": s_name,
                "latest_hits": latest_hits,
                "active_days": len(curve_points),
                "evaluated_samples": evaluated_n,
                "sufficient_samples": evaluated_n >= MIN_EVALUATED_SAMPLES,
                "avg_return_pct": round(avg_ret, 2) if avg_ret is not None else None,
                "win_rate_pct": round(win_rate, 1) if win_rate is not None else None,
                "payoff_ratio": payoff_ratio,
                "benchmark_return_pct": round(bench_avg, 2) if bench_avg is not None else None,
                "excess_return_pct": round(excess_avg, 2) if excess_avg is not None else None,
                "cum_return_pct": round(cum_ret, 2) if evaluated_n > 0 else None,
                "cum_excess_pct": round(cum_excess, 2) if (evaluated_n > 0 and bench_vals) else None,
            })
            series_map[s_name] = curve_points

        # 排序规则（赢多亏少第一，胜率辅助验证）：
        # 1) 达标样本数优先，小样本排在达标策略之后
        # 2) 超额收益（无基准时用平均收益）降序 -> 衡量“赢多亏少”
        # 3) 胜率降序 -> 衡量收益稳定性
        # 4) 平均收益降序
        def sort_key(item: Dict[str, Any]) -> Tuple[int, int, float, float, float]:
            n = item["evaluated_samples"]
            has_data = 1 if n > 0 else 0
            is_sufficient = 1 if n >= MIN_EVALUATED_SAMPLES else 0
            expectancy = item["excess_return_pct"] if item["excess_return_pct"] is not None else item["avg_return_pct"]
            exp_val = expectancy if expectancy is not None else -9999.0
            win_val = item["win_rate_pct"] if item["win_rate_pct"] is not None else -1.0
            avg_val = item["avg_return_pct"] if item["avg_return_pct"] is not None else -9999.0
            return (-has_data, -is_sufficient, -exp_val, -win_val, -avg_val)

        strat_rows.sort(key=sort_key)
        for idx, item in enumerate(strat_rows, start=1):
            item["rank"] = idx if item["evaluated_samples"] > 0 else None

        horizons_output[h_key] = {
            "leaderboard": strat_rows,
            "series": series_map,
        }

    return {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "rolling_window_days": ROLLING_DAYS,
        "default_horizon": DEFAULT_HORIZON,
        "min_evaluated_samples": MIN_EVALUATED_SAMPLES,
        "ranking_rule": "expectancy_first_winrate_second",
        "snapshot_count": len(snapshots),
        "date_range": {
            "start": dates[0] if dates else None,
            "end": dates[-1] if dates else None,
        },
        "horizons": horizons_output,
    }


def main() -> None:
    STOCK_DIR.mkdir(parents=True, exist_ok=True)
    snapshots = load_history_snapshots(ROLLING_DAYS)
    result = build_benchmark_perf(snapshots)
    OUTPUT_FILE.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"[OK] 已生成 {OUTPUT_FILE.relative_to(REPO_ROOT)} "
        f"(滚动窗口: 近{ROLLING_DAYS}交易日, 实际快照: {result['snapshot_count']}, "
        f"区间: {result['date_range']['start']} ~ {result['date_range']['end']})"
    )


if __name__ == "__main__":
    main()
