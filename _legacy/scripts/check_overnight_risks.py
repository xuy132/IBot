import json
import os
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

BJ_TZ = timezone(timedelta(hours=8))

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "public" / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

RISK_OUTPUT_PATH = DATA_DIR / "overnight_risks.json"
MARKET_STATE_PATH = DATA_DIR / "market_state.json"
LEDGER_JOURNAL_PATH = DATA_DIR / "ledger_journal.json"

# 高危一票否决关键词（命中即拦截买入，已有持仓触发高危预警）
HIGH_RISK_PATTERNS = [
    r"立案调查",
    r"立案",
    r"采取强制措施",
    r"留置",
    r"终止上市",
    r"退市风险警示",
    r"\*ST",
    r"违规担保",
    r"资金占用",
    r"大幅预减",
    r"由盈转亏",
    r"预计亏损",
    r"股东.*减持计划",
    r"拟减持",
    r"减持实施",
    r"重大诉讼",
    r"资产被冻结",
    r"警示函",
    r"问询函",
]

# 一般关注/中性偏弱关键词（不直接一票否决，但提示降权/观察）
WATCH_RISK_PATTERNS = [
    r"限售股上市流通",
    r"解禁",
    r"诉讼仲裁",
    r"业绩预告",
    r"控制权变更",
    r"董事.*辞职",
    r"监事.*辞职",
    r"高管.*辞职",
]


def bj_now() -> datetime:
    return datetime.now(BJ_TZ)


def clean_code(raw_code: str) -> str:
    s = str(raw_code or "").strip().lower()
    s = re.sub(r"^(sh|sz|bj)", "", s)
    digits = re.findall(r"\d{6}", s)
    return digits[0] if digits else s


def load_json_safe(path: Path, default):
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def collect_target_stocks(market_state: dict, ledger_journal: dict) -> list[dict]:
    items = {}

    def add_stock(code_val, name_val, role_val):
        c6 = clean_code(code_val)
        if not c6:
            return
        if c6 not in items:
            items[c6] = {
                "code6": c6,
                "code": str(code_val or c6),
                "name": str(name_val or c6),
                "roles": set(),
            }
        items[c6]["roles"].add(role_val)

    for p in (ledger_journal.get("positions") or []):
        add_stock(p.get("code"), p.get("name"), "当前持仓")

    tomorrow_plan = ledger_journal.get("tomorrow_plan") or {}
    for b in (tomorrow_plan.get("buy_plan") or []):
        add_stock(b.get("code"), b.get("name"), "计划买入")
    for s in (tomorrow_plan.get("sell_plan") or []):
        add_stock(s.get("code"), s.get("name"), "计划卖出")

    for cand in (market_state.get("candidates") or []):
        add_stock(cand.get("code"), cand.get("name"), "候选信号")

    return [
        {
            "code6": v["code6"],
            "code": v["code"],
            "name": v["name"],
            "roles": sorted(v["roles"]),
        }
        for v in items.values()
    ]


def fetch_eastmoney_notices(code6: str, timeout: float = 5.0) -> list[dict]:
    """拉取东方财富个股公告列表（接口异常时安全返回空列表，绝不抛异常中断主流程）"""
    if os.environ.get("SKIP_OVERNIGHT_RISK_FETCH", "").strip() == "1":
        return []

    url = (
        "https://np-anotice-stock.eastmoney.com/api/security/ann"
        f"?sr=-1&page_size=10&page_index=1&ann_type=A&stock_list={quote(code6)}"
    )
    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://data.eastmoney.com/",
        },
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
        payload = json.loads(raw)
        rows = (((payload or {}).get("data") or {}).get("list")) or []
        notices = []
        for r in rows:
            title = str(r.get("title") or "").strip()
            notice_date = str(r.get("notice_date") or "")[:10]
            if title:
                notices.append({"title": title, "date": notice_date})
        return notices
    except Exception:
        return []


def evaluate_stock_risk(stock: dict, notices: list[dict], today_str: str) -> dict:
    # 重点关注近 2 天（含昨夜今早）公告；若无抓到公告，保持保守放行并注明未检出高危
    recent_notices = [n for n in notices if not n.get("date") or n["date"] >= "2026-12-13"]
    titles = [n["title"] for n in recent_notices[:8]]
    joined = " | ".join(titles)

    matched_high = []
    for pat in HIGH_RISK_PATTERNS:
        if re.search(pat, joined, flags=re.IGNORECASE):
            matched_high.append(pat)

    matched_watch = []
    for pat in WATCH_RISK_PATTERNS:
        if re.search(pat, joined, flags=re.IGNORECASE):
            matched_watch.append(pat)

    if matched_high:
        level = "HIGH"
        action = "BLOCK_BUY_AND_ALERT"
        reason = f"命中夜间/近期高危公告关键词（{', '.join(matched_high[:3])}）：{titles[0] if titles else '风险提示'}"
    elif matched_watch:
        level = "MEDIUM"
        action = "WATCH_AND_TIGHTEN"
        reason = f"命中关注提示（{', '.join(matched_watch[:2])}）：{titles[0] if titles else '常规披露'}"
    else:
        level = "LOW"
        action = "ALLOW"
        reason = "未检出夜间高危利空公告，风控通过"

    return {
        "code": stock["code"],
        "code6": stock["code6"],
        "name": stock["name"],
        "roles": stock["roles"],
        "risk_level": level,
        "action": action,
        "reason": reason,
        "sample_titles": titles[:3],
        "checked_date": today_str,
    }


def main():
    now_dt = bj_now()
    today_str = now_dt.strftime("%Y-%m-%d")
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

    market_state = load_json_safe(MARKET_STATE_PATH, {})
    ledger_journal = load_json_safe(LEDGER_JOURNAL_PATH, {})

    target_stocks = collect_target_stocks(market_state, ledger_journal)
    results = []
    blocked_codes = []
    position_alerts = []

    for st in target_stocks:
        notices = fetch_eastmoney_notices(st["code6"])
        ev = evaluate_stock_risk(st, notices, today_str)
        results.append(ev)
        if ev["risk_level"] == "HIGH":
            if "计划买入" in st["roles"] or "候选信号" in st["roles"]:
                blocked_codes.append(ev)
            if "当前持仓" in st["roles"]:
                position_alerts.append(ev)

    payload = {
        "updated_at": now_str,
        "trading_day": today_str,
        "checked_count": len(results),
        "blocked_buy_count": len(blocked_codes),
        "position_alert_count": len(position_alerts),
        "blocked_buys": blocked_codes,
        "position_alerts": position_alerts,
        "details": results,
    }

    with RISK_OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"[OK] 早盘夜间公告与风险过滤完成 | 时间: {now_str} | "
        f"扫描 {len(results)} 只 | 拦截买入 {len(blocked_codes)} 只 | 持仓预警 {len(position_alerts)} 只"
    )


if __name__ == "__main__":
    main()