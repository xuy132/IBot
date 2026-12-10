#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AlphaPulse · 一次性近一个月选股与分策略累计收益回溯补齐脚本（建议仅运行一次）
"""

import os
import json
from datetime import datetime, timezone, timedelta

from stock_daily import (
    DATA_DIR,
    STATS_FILE,
    TRACKER_FILE,
    STRAT_STATS_FILE,
    WEIGHTS_FILE,
    DEFAULT_WEIGHTS,
    STRATEGIES,
    CORE_UNIVERSE,
    load_json,
    save_json,
    fetch_tencent_quotes,
    fetch_daily_klines,
    score_stock_multi_strategy,
    build_t_window_tag,
    now_bj,
    log,
)

HISTORY_DIR = os.path.join(DATA_DIR, "history")


def run_backfill(lookback_trading_days: int = 20, top_k: int = 5):
    log(f"开始执行一次性近一个月回溯：目标回溯 {lookback_trading_days} 个交易日，每日挑 {top_k} 只...")
    weights = load_json(WEIGHTS_FILE, DEFAULT_WEIGHTS.copy())
    codes = [c for c, _ in CORE_UNIVERSE]
    quotes_now = fetch_tencent_quotes(codes)

    # 1. 拉取近 60 根日 K 线（足够覆盖近 1 个月 + 均线/箱体计算）
    klines_map = {}
    all_dates_set = set()
    for code, name in CORE_UNIVERSE:
        ks = fetch_daily_klines(code, count=60)
        if len(ks) >= 12:
            klines_map[code] = {"name": name, "klines": ks}
            for row in ks:
                all_dates_set.add(row["date"])

    sorted_dates = sorted(all_dates_set)
    if len(sorted_dates) < 6:
        log("可用历史交易日不足，终止回溯。")
        return

    # 留出至少 1 个交易日用于计算“次日/当日收盘印证”，倒推最近 lookback_trading_days 个交易日
    eval_dates = sorted_dates[-(lookback_trading_days + 1):-1]
    if not eval_dates:
        eval_dates = sorted_dates[:-1]

    strat_map = {
        s: {"trades": 0, "wins": 0, "cum_ret_pct": 0.0, "series": []}
        for s in STRATEGIES
    }
    strat_map["AI协同精选"] = {"trades": 0, "wins": 0, "cum_ret_pct": 0.0, "series": []}

    daily_records = []
    tracker_positions = []
    os.makedirs(HISTORY_DIR, exist_ok=True)

    # 2. 按交易日顺序回溯选股 + 盘后印证 + 分策略累计
    for idx_d, d in enumerate(eval_dates):
        day_candidates = []
        for code, pack in klines_map.items():
            ks = pack["klines"]
            # 找到当日及之前 K 线切片
            idx_k = next((i for i, r in enumerate(ks) if r["date"] == d), -1)
            if idx_k < 5:
                continue
            bar = ks[idx_k]
            prev_bar = ks[idx_k - 1]
            hist_slice = ks[max(0, idx_k - 23):idx_k + 1]

            prev_c = prev_bar["close"] if prev_bar["close"] > 0 else bar["open"]
            chg_pct = round((bar["close"] - prev_c) / prev_c * 100, 2) if prev_c > 0 else 0.0
            q_live = quotes_now.get(code, {})
            amt_yi = q_live.get("amount_yi", 12.0)

            pseudo_q = {
                "code": code,
                "name": pack["name"],
                "price": bar["close"],
                "prev_close": prev_c,
                "open": bar["open"],
                "high": bar["high"],
                "low": bar["low"],
                "chg_pct": chg_pct,
                "amount_yi": amt_yi,
                "pe": q_live.get("pe", 18.0),
                "pb": q_live.get("pb", 2.2),
                "turnover": q_live.get("turnover", 2.5),
                "vol_ratio": q_live.get("vol_ratio", 1.1),
            }
            bias_now = {s: max(-2.5, min(2.5, round(strat_map[s]["cum_ret_pct"] * 0.25, 2))) for s in STRATEGIES}
            scored = score_stock_multi_strategy(pseudo_q, hist_slice, weights, bias_now)
            if scored:
                scored["bar_idx"] = idx_k
                scored["ks"] = ks
                day_candidates.append(scored)

        day_candidates.sort(key=lambda x: x["q_score"], reverse=True)
        picks = day_candidates[:top_k]

        rev_items = []
        day_rets = []
        hit_cnt = 0

        for it in picks:
            ks = it["ks"]
            k_i = it["bar_idx"]
            bar = ks[k_i]
            buy_p = float(bar["open"] if bar["open"] > 0 else it["price"])
            close_p = float(bar["close"])
            stop_p = float(it.get("stop_price") or round(buy_p * 0.962, 2))
            ret_pct = round((close_p - buy_p) / buy_p * 100, 2) if buy_p > 0 else 0.0
            day_rets.append(ret_pct)
            is_hit = ret_pct > 0
            if is_hit:
                hit_cnt += 1

            # 计算截至最新交易日已走过的交易日数（最多 10 个交易日）
            elapsed_td = min(10, max(1, len(ks) - 1 - k_i))
            latest_bar = ks[min(len(ks) - 1, k_i + elapsed_td)]
            latest_p = float(latest_bar["close"])
            cum_window_pct = round((latest_p - buy_p) / buy_p * 100, 2) if buy_p > 0 else ret_pct

            if close_p < stop_p or ret_pct <= -3.5:
                action = "触发卖出"
                status_code = "sold"
                exit_reason = f"收盘{close_p:.2f}破失效价{stop_p:.2f}卖出"
            else:
                action = "继续持有"
                status_code = "expired" if elapsed_td >= 10 else "hold"
                exit_reason = "满10日到期结清" if elapsed_td >= 10 else ""

            advice = f"{action} · 失效底线 {stop_p:.2f}（回溯口径）"
            rev_items.append({
                "code": it["code"],
                "name": it["name"],
                "strategy": it["strategy"],
                "strategies": it["strategies"],
                "ai_tag": False,
                "ref_price": round(buy_p, 2),
                "close_price": round(close_p, 2),
                "stop_price": stop_p,
                "change_pct": ret_pct,
                "hit": is_hit,
                "action": action,
                "advice": advice,
                "actual": f"{action} · {'命中上涨' if is_hit else '未涨'}",
            })

            pos_obj = {
                "code": it["code"],
                "name": it["name"],
                "entry_date": d,
                "entry_price": round(buy_p, 2),
                "last_price": round(latest_p, 2),
                "stop_price": stop_p,
                "cum_ret_pct": cum_window_pct,
                "trading_days": elapsed_td,
                "status": status_code,
                "exit_reason": exit_reason,
                "strategy": it["strategy"],
                "strategies": it["strategies"],
                "ai_tag": False,
            }
            if elapsed_td <= 10:
                tracker_positions.append(pos_obj)

            for s in it["strategies"]:
                if s in strat_map:
                    rec = strat_map[s]
                    rec["trades"] += 1
                    if ret_pct > 0:
                        rec["wins"] += 1
                    rec["cum_ret_pct"] = round(rec["cum_ret_pct"] + ret_pct * 0.25, 2)

        for s, rec in strat_map.items():
            rec["series"].append({"date": d, "cum_ret_pct": rec["cum_ret_pct"]})

        avg_d_ret = round(sum(day_rets) / len(day_rets), 2) if day_rets else 0.0
        wr_d = round(hit_cnt / len(rev_items) * 100, 1) if rev_items else 0.0
        daily_records.append({"date": d, "ret_pct": avg_d_ret})

        # 保存单日复盘归档，方便后续查看历史日期
        hist_file = os.path.join(HISTORY_DIR, f"review_{d}.json")
        save_json(hist_file, {
            "date": d,
            "pred_date": d,
            "backfilled": True,
            "total": len(rev_items),
            "correct": hit_cnt,
            "winrate": wr_d,
            "avg_ret_pct": avg_d_ret,
            "evolve_summary": f"历史回溯补齐（{d}）· 池均幅 {avg_d_ret:+.2f}%",
            "items": rev_items,
            "t_window_tracker": [
                {**p, "t_tag": build_t_window_tag(p)}
                for p in tracker_positions
                if p["entry_date"] == d and build_t_window_tag(p)
            ],
        })

    # 3. 写入 strategy_stats.json、stats.json 与 tracker.json
    save_json(STRAT_STATS_FILE, {
        "updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
        "backfilled_days": len(eval_dates),
        "strategies": strat_map,
    })

    nav = 1.0
    peak = 1.0
    max_dd = 0.0
    win_days = 0
    gains, losses = [], []
    for r in daily_records:
        rp = float(r["ret_pct"])
        nav *= (1.0 + rp / 100.0)
        peak = max(peak, nav)
        dd = (nav - peak) / peak * 100.0
        max_dd = min(max_dd, dd)
        if rp > 0:
            win_days += 1
            gains.append(rp)
        elif rp < 0:
            losses.append(abs(rp))

    save_json(STATS_FILE, {
        "cum_ret_pct": round((nav - 1.0) * 100.0, 2),
        "overall_winrate": round(win_days / len(daily_records) * 100.0, 1) if daily_records else 0.0,
        "payoff_ratio": round((sum(gains) / len(gains)) / (sum(losses) / len(losses)), 2) if (gains and losses) else 0.0,
        "max_drawdown_pct": round(max_dd, 2),
        "records": daily_records,
    })

    save_json(TRACKER_FILE, {"positions": tracker_positions})
    log(f"近一个月回溯补齐完成：共回溯 {len(eval_dates)} 个交易日（{eval_dates[0]} ~ {eval_dates[-1]}）。")


if __name__ == "__main__":
    run_backfill(lookback_trading_days=20, top_k=5)
