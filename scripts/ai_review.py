#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
调用 Grok API：只消费 Python 已算好的结构化特征与账本状态。
关闭联网搜索；按 trade_date 幂等缓存；输出严格 JSON Schema。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime
from typing import Any, Dict, Optional

import pytz
from jsonschema import Draft202012Validator

BJ = pytz.timezone("Asia/Shanghai")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "public", "data")
SNAPSHOT_PATH = os.path.join(DATA_DIR, "market_snapshot.json")
LEDGER_PATH = os.path.join(DATA_DIR, "ledger.json")
SIGNAL_PATH = os.path.join(DATA_DIR, "signal.json")
CACHE_DIR = os.path.join(DATA_DIR, ".ai_cache")

SIGNAL_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": [
        "trade_date", "as_of", "data_verified", "allow_trade",
        "market_regime", "position_advice", "candidates", "risk_flags", "ai_summary"
    ],
    "properties": {
        "trade_date": {"type": "string"},
        "as_of": {"type": "string"},
        "data_verified": {"type": "boolean"},
        "allow_trade": {"type": "boolean"},
        "market_regime": {
            "type": "string",
            "enum": ["启动", "发酵", "高潮", "分歧", "退潮", "冰点", "未知"]
        },
        "position_advice": {
            "type": "object",
            "required": ["level", "max_positions", "note"],
            "properties": {
                "level": {"type": "string", "enum": ["空仓", "试错", "正常", "积极"]},
                "max_positions": {"type": "integer", "minimum": 0, "maximum": 2},
                "cash_ratio": {"type": "number"},
                "note": {"type": "string"}
            }
        },
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["code", "name", "action", "reason"],
                "properties": {
                    "code": {"type": "string"},
                    "name": {"type": "string"},
                    "action": {"type": "string", "enum": ["观察", "低吸", "等待", "回避"]},
                    "reason": {"type": "string"},
                    "stop_loss_pct": {"type": "number"},
                    "time_stop_days": {"type": "integer"}
                }
            }
        },
        "force_exit": {
            "type": "array",
            "items": {"type": "object"}
        },
        "risk_flags": {"type": "array", "items": {"type": "string"}},
        "ai_summary": {"type": "string"},
        "model": {"type": "string"},
        "cached": {"type": "boolean"}
    }
}


def now_bj() -> datetime:
    return datetime.now(BJ)


def load_json(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def cache_key(trade_date: str, payload_hash: str) -> str:
    return f"{trade_date}_{payload_hash[:12]}.json"


def payload_fingerprint(features: Dict[str, Any]) -> str:
    raw = json.dumps(features, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_features(snap: Dict[str, Any], ledger: Dict[str, Any]) -> Dict[str, Any]:
    """只提取结构化特征，不让模型自己搜网"""
    breadth = snap.get("breadth") or {}
    state = ledger.get("state") or {}
    return {
        "trade_date": snap.get("trade_date"),
        "data_verified": bool(snap.get("data_verified")),
        "indices": {
            k: {"pct": v.get("pct"), "price": v.get("price")}
            for k, v in (snap.get("indices") or {}).items()
        },
        "breadth": {
            "up_count": breadth.get("up_count"),
            "down_count": breadth.get("down_count"),
            "limit_up_count": breadth.get("limit_up_count"),
            "limit_down_count": breadth.get("limit_down_count"),
            "total_amount": breadth.get("total_amount"),
        },
        "limit_up_sample": [
            {"code": x.get("code"), "name": x.get("name"), "pct": x.get("pct")}
            for x in (snap.get("limit_up_pool") or [])[:15]
        ],
        "board_ladder_top": (snap.get("board_ladder") or [])[:10],
        "ledger": {
            "equity": ledger.get("equity"),
            "cash": ledger.get("cash"),
            "positions_count": len(ledger.get("positions") or []),
            "force_exit_codes": state.get("force_exit_codes") or [],
            "allow_trade": state.get("allow_trade"),
            "selector_quarantine": state.get("selector_quarantine"),
            "quarantine_reason": state.get("quarantine_reason"),
            "consecutive_loss_trades": state.get("consecutive_loss_trades"),
            "consecutive_loss_days": state.get("consecutive_loss_days"),
            "drawdown": ledger.get("drawdown"),
        },
        "hard_rules": {
            "initial_cash": 50000,
            "max_positions": 2,
            "max_hold_days": 10,
            "hard_stop_pct": -0.05,
            "no_continuous_loss_over_1_month": True,
        }
    }


SYSTEM_PROMPT = """你是A股实战风控总监，服务对象为5万本金小资金账户。
硬约束（不可违反）：
1. 最多同时持有1-2只；10个交易日硬时间止损。
2. 连续2笔亏损或近10笔胜率<30%且净值为负 → 选股器隔离，仓位上限归0。
3. 绝不接受连续亏损超过1个月。
4. 你只能基于输入的结构化特征做判断，禁止假设未提供的新闻或数据。
5. 若 data_verified=false 或 selector_quarantine=true，必须给出 空仓，allow_trade 视为 false。
6. 输出必须是严格 JSON，不要 Markdown 代码块，不要多余解释。

输出 JSON 字段：
{
  "trade_date": "...",
  "as_of": "ISO时间",
  "data_verified": true/false,
  "allow_trade": true/false,
  "market_regime": "启动|发酵|高潮|分歧|退潮|冰点|未知",
  "position_advice": {
    "level": "空仓|试错|正常|积极",
    "max_positions": 0-2,
    "cash_ratio": 0-1,
    "note": "一句话"
  },
  "candidates": [
    {"code":"","name":"","action":"观察|低吸|等待|回避","reason":"","stop_loss_pct":-0.05,"time_stop_days":10}
  ],
  "force_exit": [],
  "risk_flags": ["字符串数组"],
  "ai_summary": "3-5句中文盘面与操作结论"
}
"""


def call_grok(features: Dict[str, Any]) -> Dict[str, Any]:
    api_key = os.environ.get("XAI_API_KEY") or os.environ.get("GROK_API_KEY")
    if not api_key:
        raise RuntimeError("缺少环境变量 XAI_API_KEY")

    # 使用 OpenAI 兼容接口指向 xAI
    from openai import OpenAI
    client = OpenAI(
        api_key=api_key,
        base_url="https://api.x.ai/v1",
    )
    # 明确不开启任何 tools / 搜索
    resp = client.chat.completions.create(
        model=os.environ.get("GROK_MODEL", "grok-3"),
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "请严格根据以下结构化特征输出 JSON：\n"
                + json.dumps(features, ensure_ascii=False, indent=2)
            },
        ],
        temperature=0.2,
        # 不传 tools，确保关闭搜索
    )
    text = resp.choices[0].message.content or ""
    text = text.strip()
    if text.startswith("```"):
        # 容错剥代码块
        lines = text.split("\n")
        lines = [ln for ln in lines if not ln.startswith("```")]
        text = "\n".join(lines)
    data = json.loads(text)
    return data


def fallback_signal(features: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """API 失败或校验失败时的安全空仓信号"""
    verified = bool(features.get("data_verified"))
    quarantine = bool((features.get("ledger") or {}).get("selector_quarantine"))
    allow = verified and not quarantine
    return {
        "trade_date": features.get("trade_date"),
        "as_of": now_bj().isoformat(timespec="seconds"),
        "data_verified": verified,
        "allow_trade": False if not allow else False,  # 失败一律偏保守
        "market_regime": "未知",
        "position_advice": {
            "level": "空仓",
            "max_positions": 0,
            "cash_ratio": 1.0,
            "note": f"AI不可用或校验失败，强制空仓：{reason}",
        },
        "candidates": [],
        "force_exit": (features.get("ledger") or {}).get("force_exit_codes") or [],
        "risk_flags": [f"AI_FALLBACK:{reason}"],
        "ai_summary": f"因 {reason}，今日不生成积极信号，保持空仓观望。",
        "model": "fallback",
        "cached": False,
    }


def validate_signal(obj: Dict[str, Any]) -> Optional[str]:
    v = Draft202012Validator(SIGNAL_SCHEMA)
    errors = sorted(v.iter_errors(obj), key=lambda e: e.path)
    if not errors:
        return None
    return "; ".join([f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors[:5]])


def main() -> int:
    force = os.environ.get("FORCE_AI", "").strip() == "1"
    snap = load_json(SNAPSHOT_PATH, {})
    ledger = load_json(LEDGER_PATH, {})
    if not snap:
        print("[ai_review] 无 market_snapshot，退出", file=sys.stderr)
        return 1

    trade_date = snap.get("trade_date") or now_bj().strftime("%Y-%m-%d")
    features = build_features(snap, ledger or {})
    fp = payload_fingerprint(features)
    os.makedirs(CACHE_DIR, exist_ok=True)
    cpath = os.path.join(CACHE_DIR, cache_key(trade_date, fp))

    if not force and os.path.exists(cpath):
        cached = load_json(cpath)
        if cached:
            cached["cached"] = True
            save_json(SIGNAL_PATH, cached)
            print(f"[ai_review] cache hit {trade_date}")
            return 0

    # 数据未校验时不调用付费 API，直接安全空仓
    if not features.get("data_verified"):
        sig = fallback_signal(features, "data_verified=false")
        save_json(SIGNAL_PATH, sig)
        save_json(cpath, sig)
        print("[ai_review] data_verified=false → 空仓信号")
        return 0

    try:
        raw = call_grok(features)
        # 强制覆盖由 Python 决定的硬字段
        raw["trade_date"] = trade_date
        raw["as_of"] = now_bj().isoformat(timespec="seconds")
        raw["data_verified"] = bool(features.get("data_verified"))
        # allow_trade 以账本为准
        ledger_allow = bool((features.get("ledger") or {}).get("allow_trade"))
        raw["allow_trade"] = bool(raw.get("allow_trade")) and ledger_allow and raw["data_verified"]
        if (features.get("ledger") or {}).get("selector_quarantine"):
            raw["allow_trade"] = False
            raw["position_advice"] = {
                "level": "空仓",
                "max_positions": 0,
                "cash_ratio": 1.0,
                "note": (features.get("ledger") or {}).get("quarantine_reason") or "选股器隔离",
            }
        raw["force_exit"] = (features.get("ledger") or {}).get("force_exit_codes") or []
        raw["model"] = os.environ.get("GROK_MODEL", "grok-3")
        raw["cached"] = False

        err = validate_signal(raw)
        if err:
            print(f"[ai_review] schema 校验失败: {err}", file=sys.stderr)
            raw = fallback_signal(features, f"schema:{err}")
        save_json(SIGNAL_PATH, raw)
        save_json(cpath, raw)
        print(f"[ai_review] OK regime={raw.get('market_regime')} allow={raw.get('allow_trade')}")
        return 0
    except Exception as e:
        print(f"[ai_review] 调用失败: {type(e).__name__}: {e}", file=sys.stderr)
        sig = fallback_signal(features, str(e))
        save_json(SIGNAL_PATH, sig)
        return 2


if __name__ == "__main__":
    sys.exit(main())
