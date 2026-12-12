#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/post_review_ledger.py
阶段 3 核心脚本：10万实盘模拟账本（2027-01-01 清零起跑）+ 交易日历双联验证 + 隔日明日锦囊。

规则说明：
1. 2026-12-31 及之前：标记为“2026沙盒试跑期”，不占用 2027-01-01 清零后的正式 100,000 元账本。
2. 2027-01-01（含）起：初始本金 100,000.00 元清零起跑；单笔买入上限 20,000 元；
   单笔小于 2 万元按买卖各扣 10 元摩擦成本（开仓扣 10 元、平仓扣 10 元）。
3. 交易日历双联验证：交叉校验 stock/history/*.json 与 stock/verifications/*.json 的日期一致性与缺漏。
4. 隔日明日锦囊：结合最新情绪底座、连板高度与精选池标的生成明日仓位与操作锦囊。
5. 产出 stock/ledger.json，供前端第四层收盘复盘中心展示。
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


REPO_ROOT = Path(__file__).resolve().parent.parent
STOCK_DIR = REPO_ROOT / "stock"
TODAY_FILE = STOCK_DIR / "today.json"
REVIEW_FILE = STOCK_DIR / "review.json"
HISTORY_DIR = STOCK_DIR / "history"
VERIF_DIR = STOCK_DIR / "verifications"
SENTIMENT_FILE = STOCK_DIR / "sentiment_history.json"
OUTPUT_FILE = STOCK_DIR / "ledger.json"

RESET_DATE = "2027-01-01"
INITIAL_CAPITAL = 100000.0
MAX_SINGLE_POS_AMOUNT = 20000.0
MAX_OPEN_POSITIONS = 5
BUY_FRICTION_YUAN = 10.0
SELL_FRICTION_YUAN = 10.0


def normalize_code(raw: Any) -> str:
    if raw is None:
        return ""
    m = re.search(r"(\d{6})", str(raw).strip())
    return m.group(1) if m else ""


def to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip().replace("%", "").replace(",", "")
    if not s or s in {"--", "None", "null", "nan", "NaN"}:
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def read_json_safe(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def read_list_safe(path: Path) -> List[Any]:
    if not path.exists() or not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def collect_trading_sessions() -> List[Tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]]:
    """按日期升序收集 stock/history/*.json 及对应 verifications/*.json。"""
    by_date: Dict[str, Dict[str, Any]] = {}
    if HISTORY_DIR.exists():
        for fp in sorted(HISTORY_DIR.glob("*.json")):
            obj = read_json_safe(fp)
            if not obj:
                continue
            d = str(obj.get("date") or fp.stem).strip()[:10]
            if re.match(r"^\d{4}-\d{2}-\d{2}$", d):
                by_date[d] = obj

    today_obj = read_json_safe(TODAY_FILE)
    if today_obj:
        td = str(today_obj.get("date") or "").strip()[:10]
        if re.match(r"^\d{4}-\d{2}-\d{2}$", td) and td not in by_date:
            by_date[td] = today_obj

    sessions: List[Tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]] = []
    for d in sorted(by_date.keys()):
        verif_obj = read_json_safe(VERIF_DIR / f"{d}.json")
        sessions.append((d, by_date[d], verif_obj))
    return sessions


def build_calendar_audit(sessions: List[Tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]]) -> Dict[str, Any]:
    """交易日历双联验证：比对行情归档与复盘验证归档一致性。"""
    history_dates = [d for d, _, _ in sessions]
    verif_dates = [d for d, _, v in sessions if isinstance(v, dict)]
    missing_verif = [d for d, _, v in sessions if not isinstance(v, dict)]

    # 结合 sentiment_history.json 中的交易日序列做交叉核对
    sent_list = read_list_safe(SENTIMENT_FILE)
    sent_dates = sorted({
        str(x.get("date") or "")[:10]
        for x in sent_list
        if isinstance(x, dict) and re.match(r"^\d{4}-\d{2}-\d{2}$", str(x.get("date") or "")[:10])
    })

    # 检查归档起止区间内是否有工作日未归档（排除周末）
    unarchived_weekdays: List[str] = []
    if len(history_dates) >= 2:
        try:
            start_dt = datetime.strptime(history_dates[0], "%Y-%m-%d").date()
            end_dt = datetime.strptime(history_dates[-1], "%Y-%m-%d").date()
            hist_set = set(history_dates)
            cur = start_dt
            from datetime import timedelta
            while cur <= end_dt:
                if cur.weekday() < 5 and cur.isoformat() not in hist_set:
                    unarchived_weekdays.append(cur.isoformat())
                cur += timedelta(days=1)
        except Exception:
            pass

    is_aligned = (len(missing_verif) == 0) and (len(unarchived_weekdays) == 0)
    return {
        "history_count": len(history_dates),
        "verif_count": len(verif_dates),
        "sentiment_days_count": len(sent_dates),
        "latest_history_date": history_dates[-1] if history_dates else None,
        "latest_verif_date": verif_dates[-1] if verif_dates else None,
        "missing_verif_dates": missing_verif[-10:],
        "unarchived_weekdays": unarchived_weekdays[-10:],
        "status": "aligned" if is_aligned else "attention",
        "summary": (
            f"行情归档 {len(history_dates)} 日 / 复盘归档 {len(verif_dates)} 日 · "
            + ("双联完全对齐" if is_aligned else f"待补齐复盘 {len(missing_verif)} 日 / 工作日缺口 {len(unarchived_weekdays)} 日")
        ),
    }


def extract_pool_items(snap: Dict[str, Any], verif: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    src = verif if (isinstance(verif, dict) and isinstance(verif.get("items"), list) and verif.get("items")) else snap
    rows = src.get("items") if isinstance(src, dict) and isinstance(src.get("items"), list) else []
    return [r for r in rows if isinstance(r, dict)]


def run_simulated_ledger(sessions: List[Tuple[str, Dict[str, Any], Optional[Dict[str, Any]]]]) -> Dict[str, Any]:
    """
    模拟 10 万账本：
    - 2027-01-01 之前为 2026 沙盒试跑期；
    - 2027-01-01 起初始本金 100,000.00 元清零开跑；
    - 单笔上限 20,000 元，买卖各扣 10 元摩擦成本。
    """
    live_sessions = [(d, s, v) for d, s, v in sessions if d >= RESET_DATE]
    sandbox_sessions = [(d, s, v) for d, s, v in sessions if d < RESET_DATE]

    cash = INITIAL_CAPITAL
    positions: Dict[str, Dict[str, Any]] = {}
    trades: List[Dict[str, Any]] = []
    equity_curve: List[Dict[str, Any]] = []
    total_friction = 0.0
    total_gross_pnl = 0.0
    total_net_pnl = 0.0

    for trade_date, snap, verif in live_sessions:
        items = extract_pool_items(snap, verif)
        price_map: Dict[str, Tuple[str, float, Optional[float], Optional[float]]] = {}

        for it in items:
            code = normalize_code(it.get("code") or it.get("symbol"))
            if not code:
                continue
            name = str(it.get("name") or code).strip()
            px = (
                to_float(it.get("close_price"))
                or to_float(it.get("last_price"))
                or to_float(it.get("price"))
            )
            stop_px = to_float(it.get("stop_price"))
            score = to_float(it.get("q_score"))
            if px and px > 0:
                price_map[code] = (name, px, stop_px, score)

        # 1. 先处理现有持仓的止损 / 退出判定与市值更新
        closed_codes: List[str] = []
        for code, pos in positions.items():
            info = price_map.get(code)
            cur_px = info[1] if info else pos["last_price"]
            pos["last_price"] = cur_px
            stop_px = info[2] if (info and info[2]) else pos.get("stop_price")

            should_exit = False
            exit_reason = ""
            if stop_px and cur_px <= stop_px:
                should_exit = True
                exit_reason = f"跌破止损价({stop_px:.2f})"
            elif pos.get("hold_days", 0) >= 5:
                should_exit = True
                exit_reason = "满5日周期结算"

            if should_exit:
                gross_proceeds = cur_px * pos["shares"]
                net_proceeds = gross_proceeds - SELL_FRICTION_YUAN
                gross_pnl = (cur_px - pos["entry_price"]) * pos["shares"]
                net_pnl = gross_pnl - pos["buy_friction"] - SELL_FRICTION_YUAN

                cash += net_proceeds
                total_friction += SELL_FRICTION_YUAN
                total_gross_pnl += gross_pnl
                total_net_pnl += net_pnl

                trades.append({
                    "date": trade_date,
                    "side": "SELL",
                    "code": code,
                    "name": pos["name"],
                    "shares": pos["shares"],
                    "price": round(cur_px, 2),
                    "friction": SELL_FRICTION_YUAN,
                    "net_pnl": round(net_pnl, 2),
                    "reason": exit_reason,
                })
                closed_codes.append(code)
            else:
                pos["hold_days"] = pos.get("hold_days", 0) + 1

        for code in closed_codes:
            del positions[code]

        # 2. 按高分阈值严选开仓（单笔不超过 20,000 元，最多 5 只持仓，不足阈值空仓）
        eligible = []
        for code, (name, px, stop_px, score) in price_map.items():
            if code in positions:
                continue
            if score is not None and score >= 90.0:
                eligible.append((score, code, name, px, stop_px))
        eligible.sort(key=lambda x: -x[0])

        for score, code, name, px, stop_px in eligible:
            if len(positions) >= MAX_OPEN_POSITIONS:
                break
            max_buy_budget = min(MAX_SINGLE_POS_AMOUNT, cash - BUY_FRICTION_YUAN)
            if max_buy_budget < px * 100:
                continue
            shares = int(max_buy_budget // (px * 100)) * 100
            if shares < 100:
                continue
            cost = shares * px
            cash -= (cost + BUY_FRICTION_YUAN)
            total_friction += BUY_FRICTION_YUAN
            positions[code] = {
                "code": code,
                "name": name,
                "entry_date": trade_date,
                "entry_price": round(px, 2),
                "last_price": round(px, 2),
                "stop_price": round(stop_px, 2) if stop_px else round(px * 0.963, 2),
                "shares": shares,
                "buy_friction": BUY_FRICTION_YUAN,
                "hold_days": 0,
                "entry_score": score,
            }
            trades.append({
                "date": trade_date,
                "side": "BUY",
                "code": code,
                "name": name,
                "shares": shares,
                "price": round(px, 2),
                "friction": BUY_FRICTION_YUAN,
                "net_pnl": 0.0,
                "reason": f"高分入选({score:.1f})",
            })

        # 3. 计算当日账户总权益与净值
        market_val = sum(p["shares"] * p["last_price"] for p in positions.values())
        total_equity = cash + market_val
        ret_pct = ((total_equity - INITIAL_CAPITAL) / INITIAL_CAPITAL) * 100.0
        equity_curve.append({
            "date": trade_date,
            "equity": round(total_equity, 2),
            "cash": round(cash, 2),
            "market_val": round(market_val, 2),
            "return_pct": round(ret_pct, 2),
            "positions_count": len(positions),
        })

    current_market_val = sum(p["shares"] * p["last_price"] for p in positions.values())
    current_equity = cash + current_market_val
    current_ret_pct = ((current_equity - INITIAL_CAPITAL) / INITIAL_CAPITAL) * 100.0

    open_list = [
        {
            "code": p["code"],
            "name": p["name"],
            "shares": p["shares"],
            "entry_price": p["entry_price"],
            "last_price": p["last_price"],
            "stop_price": p["stop_price"],
            "float_pnl_pct": round(((p["last_price"] - p["entry_price"]) / max(1e-6, p["entry_price"])) * 100.0, 2),
            "hold_days": p["hold_days"],
        }
        for p in positions.values()
    ]

    latest_session_date = sessions[-1][0] if sessions else ""
    is_sandbox = latest_session_date < RESET_DATE

    return {
        "phase": "2026 沙盒试跑期" if is_sandbox else "2027 实盘模拟期",
        "reset_date": RESET_DATE,
        "initial_capital": INITIAL_CAPITAL,
        "max_single_position": MAX_SINGLE_POS_AMOUNT,
        "friction_rule": f"单笔<2万买卖各扣 {int(BUY_FRICTION_YUAN)}/{int(SELL_FRICTION_YUAN)} 元",
        "sandbox_sessions_count": len(sandbox_sessions),
        "live_sessions_count": len(live_sessions),
        "cash": round(cash, 2),
        "market_val": round(current_market_val, 2),
        "total_equity": round(current_equity, 2),
        "return_pct": round(current_ret_pct, 2),
        "gross_pnl": round(total_gross_pnl, 2),
        "net_pnl": round(total_net_pnl, 2),
        "total_friction": round(total_friction, 2),
        "open_positions": open_list,
        "recent_trades": trades[-12:],
        "equity_curve": equity_curve,
    }


def build_tomorrow_brief(
    latest_date: str,
    snap: Optional[Dict[str, Any]],
    review: Optional[Dict[str, Any]],
    ledger: Dict[str, Any],
) -> Dict[str, Any]:
    """生成隔日明日锦囊：结合情绪底座、连板高度与高分标的给出仓位建议与盯盘要点。"""
    src = review if isinstance(review, dict) else (snap if isinstance(snap, dict) else {})
    ms = src.get("micro_sentiment") if isinstance(src.get("micro_sentiment"), dict) else {}
    regime_tag = str(ms.get("regime_tag") or "").strip() or "分歧震荡"
    max_board = ms.get("max_board")
    items = extract_pool_items(snap or {}, review)

    high_score_names = []
    for it in items:
        sc = to_float(it.get("q_score")) or 0.0
        if sc >= 92.0:
            high_score_names.append(f"{it.get('name') or it.get('code')}({sc:.1f})")

    if "主升" in regime_tag or "强势" in regime_tag:
        pos_advice = "建议仓位上限 60%~80%（单票≤2万）"
        focus_advice = "顺势聚焦高共振与低上方套牢筹码标的，严防尾盘无量冲高回落。"
    elif "冰点" in regime_tag or "退潮" in regime_tag:
        pos_advice = "建议仓位上限 0%~20%（严格空仓或试探）"
        focus_advice = "不盲目接飞刀，等情绪企稳与连板梯队重新修复后再加大出手。"
    else:
        pos_advice = "建议仓位上限 20%~40%（单票≤2万，不足高分阈值空仓）"
        focus_advice = "分歧期重承接轻追高，开盘守住均线与止损纪律，盘中不盲目追高炸板股。"

    top_watch = "、".join(high_score_names[:4]) if high_score_names else "暂无 ≥92 分高分标的，优先观察"
    board_text = f"最高 {max_board} 板" if max_board is not None else "连板高度观察中"

    return {
        "for_after_date": latest_date or "--",
        "regime_tag": regime_tag,
        "board_text": board_text,
        "position_advice": pos_advice,
        "focus_advice": focus_advice,
        "top_watch": top_watch,
        "discipline_note": f"单笔上限 {int(MAX_SINGLE_POS_AMOUNT):,} 元 · 买卖摩擦各 {int(BUY_FRICTION_YUAN)} 元 · 跌破止损坚决执行",
    }


def main() -> None:
    STOCK_DIR.mkdir(parents=True, exist_ok=True)
    sessions = collect_trading_sessions()
    latest_date = sessions[-1][0] if sessions else ""
    latest_snap = sessions[-1][1] if sessions else read_json_safe(TODAY_FILE)
    latest_verif = sessions[-1][2] if sessions else read_json_safe(REVIEW_FILE)
    review_obj = read_json_safe(REVIEW_FILE) or latest_verif

    calendar_audit = build_calendar_audit(sessions)
    ledger = run_simulated_ledger(sessions)
    tomorrow_brief = build_tomorrow_brief(latest_date, latest_snap, review_obj, ledger)

    payload = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "latest_date": latest_date,
        "ledger": ledger,
        "calendar_audit": calendar_audit,
        "tomorrow_brief": tomorrow_brief,
    }

    OUTPUT_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"[OK] 已生成 {OUTPUT_FILE.relative_to(REPO_ROOT)} "
        f"(阶段: {ledger['phase']}, 净值: {ledger['total_equity']:.2f}, 日历状态: {calendar_audit['status']})"
    )


if __name__ == "__main__":
    main()
