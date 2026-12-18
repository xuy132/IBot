#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ai_review.py — Grok API 审查（关搜索、幂等缓存、JSON Schema 校验）
严禁篡改 Python 算出的价格锚与 allow_trade。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
import pytz

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "public" / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
BJT = pytz.timezone("Asia/Shanghai")

XAI_URL = "https://api.x.ai/v1/chat/completions"
DEFAULT_MODEL = "grok-3"


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default if default is not None else {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def build_prompt(selector: Dict, ledger: Dict, snap: Dict) -> str:
    cands = selector.get("candidates") or []
    stats = ledger.get("stats") or {}
    positions = ledger.get("positions") or []
    lines = [
        "你是 A 股短线风控审查助手。只基于以下结构化特征输出 JSON，禁止编造价格或修改 allow_trade。",
        f"trade_date: {selector.get('trade_date')}",
        f"strategy: {selector.get('strategy')}",
        f"market_gate_ok: {selector.get('market_gate_ok')}",
        f"limit_up_non_st: {(snap.get('breadth') or {}).get('limit_up_non_st')}",
        f"ledger_allow_trade: {ledger.get('allow_trade')}",
        f"selector_quarantine: {ledger.get('selector_quarantine')}",
        f"nav: {stats.get('nav')}",
        f"winrate: {stats.get('winrate')}",
        f"open_positions: {len(positions)}",
        "candidates:",
    ]
    for c in cands:
        lines.append(
            f"  - {c.get('code')} {c.get('name')} entry={c.get('entry_ref_price')} "
            f"sl={c.get('stop_loss_price')} tp={c.get('take_profit_price')} "
            f"alpha={c.get('alpha_score')} vol_ratio={c.get('vol_ratio')} "
            f"limit_up_date={c.get('limit_up_date')}"
        )
    lines.append(
        "请输出严格 JSON 对象，字段："
        '{"sector_concentration_warning": string, '
        '"volume_price_risk_notes": [string], '
        '"per_candidate": [{"code": string, "risk_level": "LOW|MEDIUM|HIGH", "note": string}], '
        '"overall_stance": "AGGRESSIVE|NEUTRAL|DEFENSIVE", '
        '"summary": string}'
    )
    return "\n".join(lines)


def call_grok(prompt: str, api_key: str, model: str) -> Optional[Dict]:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a cautious A-share short-term risk reviewer. Output valid JSON only. Never alter price anchors or allow_trade."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    # 明确不挂 tools
    try:
        r = requests.post(XAI_URL, headers=headers, json=body, timeout=60)
        r.raise_for_status()
        data = r.json()
        content = data["choices"][0]["message"]["content"]
        return json.loads(content)
    except Exception as e:
        print(f"[WARN] Grok API failed: {e}")
        return None


def validate_ai(obj: Any) -> Dict:
    if not isinstance(obj, dict):
        return {
            "sector_concentration_warning": "AI_INVALID",
            "volume_price_risk_notes": ["AI response invalid"],
            "per_candidate": [],
            "overall_stance": "DEFENSIVE",
            "summary": "AI review unavailable",
        }
    return {
        "sector_concentration_warning": str(obj.get("sector_concentration_warning") or ""),
        "volume_price_risk_notes": list(obj.get("volume_price_risk_notes") or [])[:8],
        "per_candidate": list(obj.get("per_candidate") or [])[:5],
        "overall_stance": str(obj.get("overall_stance") or "NEUTRAL"),
        "summary": str(obj.get("summary") or ""),
    }


def main() -> int:
    force = os.environ.get("FORCE_AI", "").strip() == "1"
    api_key = os.environ.get("XAI_API_KEY", "").strip()
    model = os.environ.get("GROK_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL

    selector = load_json(DATA_DIR / "selector_raw.json", {})
    ledger = load_json(DATA_DIR / "ledger_state.json", {})
    snap = load_json(DATA_DIR / "market_snapshot.json", {})
    existing = load_json(DATA_DIR / "signal.json", {})

    trade_date = selector.get("trade_date") or snap.get("trade_date") or datetime.now(BJT).strftime("%Y-%m-%d")

    # 幂等：当日已有且非 FORCE 则跳过 API
    if (
        not force
        and existing.get("trade_date") == trade_date
        and existing.get("ai_review")
        and existing.get("candidates") is not None
    ):
        print(f"[SKIP] signal.json already exists for {trade_date}")
        return 0

    ai_result = None
    if api_key and (selector.get("candidates") or force):
        prompt = build_prompt(selector, ledger, snap)
        raw = call_grok(prompt, api_key, model)
        ai_result = validate_ai(raw)
    else:
        ai_result = {
            "sector_concentration_warning": "NO_API_KEY or empty candidates",
            "volume_price_risk_notes": [],
            "per_candidate": [],
            "overall_stance": "NEUTRAL",
            "summary": "AI review skipped",
        }

    # 合并 candidates，附加 AI 备注，但绝不改锚点
    cands = []
    for c in selector.get("candidates") or []:
        cc = dict(c)
        # 找 AI 备注
        note = ""
        risk = "MEDIUM"
        for pc in ai_result.get("per_candidate") or []:
            if str(pc.get("code")) == str(c.get("code")):
                note = str(pc.get("note") or "")
                risk = str(pc.get("risk_level") or "MEDIUM")
                break
        cc["ai_risk_level"] = risk
        cc["ai_note"] = note
        cc["status"] = cc.get("status") or "PENDING_PREMARKET"
        cands.append(cc)

    signal = {
        "trade_date": trade_date,
        "strategy": selector.get("strategy") or "STRONG_PULLBACK_5D",
        "data_verified": bool(selector.get("data_verified", snap.get("data_verified", False))),
        "market_gate_ok": selector.get("market_gate_ok", True),
        "gate_reason": selector.get("gate_reason") or "",
        "allow_trade": bool(ledger.get("allow_trade", True)) and not bool(ledger.get("selector_quarantine")),
        "candidates": cands,
        "ai_review": ai_result,
        "as_of": datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "eod",
        "source": "selector_raw + grok",
    }
    save_json(DATA_DIR / "signal.json", signal)
    print(f"[OK] signal.json candidates={len(cands)} allow_trade={signal['allow_trade']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
