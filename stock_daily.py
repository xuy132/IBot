#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘前机制：
- 交易日早盘前：预测「今日」可能上涨的约 50 只 → predictions/YYYY-MM-DD-today.*
- 交易日 18:00：复盘验证「今天早上的今日池」→ verifications / learning / 胜率

跟踪池 pool.json 仍独立（用户持续跟进），不替代推荐池。
"""

import os
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import akshare as ak
from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = BASE_DIR / "stock"
POOL_FILE = STOCK_DIR / "pool.json"
PRED_DIR = STOCK_DIR / "predictions"
VERI_DIR = STOCK_DIR / "verifications"
LEARN_DIR = STOCK_DIR / "learning"
STATS_DIR = STOCK_DIR / "stats"
WINRATE_FILE = STATS_DIR / "winrate.md"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
MODEL = "openai/gpt-oss-20b"

TARGET_BULLISH = 50
MAX_CANDIDATES = 90
TOP_GAINERS = 60
TOP_VOLUME = 40

BJ = ZoneInfo("Asia/Shanghai")

DISCLAIMER = """
【重要免责声明】
本系统仅供学习与研究使用，不构成任何投资建议。
「今日上涨推荐池」仅为根据公开数据生成的候选名单，不保证当日上涨。
股市有风险，投资需谨慎。请独立判断并自行承担一切后果。
"""


def now_bj():
    return datetime.now(BJ)


def ensure_dirs():
    for d in [PRED_DIR, VERI_DIR, LEARN_DIR, STATS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def load_watch_pool():
    if not POOL_FILE.exists():
        return []
    with open(POOL_FILE, "r", encoding="utf-8") as f:
        return json.load(f).get("stocks", [])


def _normalize_df(df):
    col_map = {
        "code": "代码", "name": "名称", "trade": "最新价", "price": "最新价",
        "changepercent": "涨跌幅", "change": "涨跌幅",
        "volume": "成交量", "amount": "成交额",
        "high": "最高", "low": "最低", "open": "今开", "settlement": "昨收",
    }
    df = df.copy()
    for old, new in col_map.items():
        if old in df.columns and new not in df.columns:
            df.rename(columns={old: new}, inplace=True)
    if "代码" in df.columns:
        df["代码"] = df["代码"].astype(str).str.zfill(6)
    return df


def get_spot_df():
    errors = []
    for attempt in range(2):
        try:
            print(f"东财行情 第{attempt+1}次...")
            df = _normalize_df(ak.stock_zh_a_spot_em())
            print(f"东财成功 {len(df)} 条")
            return df
        except Exception as e:
            errors.append(str(e))
            print(f"东财失败: {e}")
            time.sleep(10)
    for attempt in range(2):
        try:
            print(f"新浪行情 第{attempt+1}次...")
            df = _normalize_df(ak.stock_zh_a_spot())
            print(f"新浪成功 {len(df)} 条")
            return df
        except Exception as e:
            errors.append(str(e))
            print(f"新浪失败: {e}")
            time.sleep(6)
    print("行情全部失败:", errors)
    return None


def extract_row(df, code: str):
    if df is None:
        return None
    code = str(code).zfill(6)
    row = df[df["代码"] == code]
    if row.empty:
        return None
    r = row.iloc[0]

    def f(key, default=0.0):
        try:
            if key not in r.index:
                return default
            val = r.get(key, default)
            return float(val) if val is not None and val == val else default
        except Exception:
            return default

    return {
        "代码": code,
        "名称": str(r.get("名称", code)),
        "最新价": f("最新价"),
        "涨跌幅": f("涨跌幅"),
        "振幅": f("振幅"),
        "最高": f("最高"),
        "最低": f("最低"),
        "今开": f("今开"),
        "昨收": f("昨收"),
        "量比": f("量比"),
        "换手率": f("换手率"),
        "成交量": f("成交量"),
        "成交额": f("成交额"),
        "市盈率-动态": f("市盈率-动态"),
        "市净率": f("市净率"),
    }


def call_llm(prompt: str, temperature=0.3, max_tokens=650) -> str:
    if not GROQ_API_KEY:
        return "【错误】未设置 GROQ_API_KEY"
    client = OpenAI(api_key=GROQ_API_KEY, base_url=GROQ_BASE_URL)
    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": "你是谨慎的A股研究助手，严格按格式输出。"},
                {"role": "user", "content": prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"【分析失败】{e}"


def analyze_one(data: dict) -> str:
    """盘前：基于昨收/现价信息，判断「今日」"""
    prompt = f"""现在是交易日盘前或日间研究场景。请根据以下公开行情，判断该股「今日」相对更可能的表现。

股票：{data['名称']}（{data['代码']}）
最新价/参考价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%
振幅：{data.get('振幅', 0)}%  量比：{data.get('量比', 0)}  换手率：{data.get('换手率', 0)}%
市盈率(动)：{data.get('市盈率-动态', 0)}  市净率：{data.get('市净率', 0)}
今开/最高/最低/昨收：{data.get('今开', 0)} / {data.get('最高', 0)} / {data.get('最低', 0)} / {data.get('昨收', 0)}

严格格式：
【今日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 5% / 10%
【信心】高 / 中 / 低
【核心理由】2-3句
【主要风险】2点

要求：保守；已大幅上涨、高位放量、估值极端时不要轻易看涨。不要预测具体点位。
"""
    return call_llm(prompt)


def parse_fields(text: str) -> dict:
    result = {"judgment": "未知", "buyable": "观望", "position": "0%", "confidence": "低"}
    for line in text.splitlines():
        if "今日判断" in line or "次日判断" in line:
            if "看涨" in line:
                result["judgment"] = "看涨"
            elif "看跌" in line:
                result["judgment"] = "看跌"
            elif "中性" in line:
                result["judgment"] = "中性"
        if "是否可买" in line:
            if "可考虑" in line:
                result["buyable"] = "可考虑"
            elif "不建议" in line:
                result["buyable"] = "不建议"
            else:
                result["buyable"] = "观望"
        if "建议仓位" in line:
            for p in ("10%", "5%", "0%"):
                if p in line:
                    result["position"] = p
                    break
        if "信心" in line:
            if "高" in line:
                result["confidence"] = "高"
            elif "中" in line:
                result["confidence"] = "中"
    return result


def conf_score(c: str) -> int:
    return {"高": 3, "中": 2, "低": 1}.get(c, 0)


def build_candidates(df, watch_list):
    candidates, seen = [], set()
    if df is None:
        for item in watch_list:
            code = str(item.get("code", "")).zfill(6)
            if code in seen:
                continue
            seen.add(code)
            candidates.append({"code": code, "name": item.get("name", code), "source": "跟踪池"})
        return candidates[:MAX_CANDIDATES]

    try:
        g = df.sort_values("涨跌幅", ascending=False).head(TOP_GAINERS)
        for _, r in g.iterrows():
            code = str(r["代码"]).zfill(6)
            name = str(r.get("名称", code))
            if code in seen or "ST" in name.upper() or name.startswith("N"):
                continue
            seen.add(code)
            candidates.append({"code": code, "name": name, "source": "涨幅榜"})
    except Exception as e:
        print("涨幅候选失败", e)

    try:
        col = "成交额" if "成交额" in df.columns else ("成交量" if "成交量" in df.columns else None)
        if col:
            v = df.sort_values(col, ascending=False).head(TOP_VOLUME)
            for _, r in v.iterrows():
                code = str(r["代码"]).zfill(6)
                name = str(r.get("名称", code))
                if code in seen or "ST" in name.upper():
                    continue
                seen.add(code)
                candidates.append({"code": code, "name": name, "source": "活跃股"})
    except Exception as e:
        print("活跃候选失败", e)

    for item in watch_list:
        code = str(item.get("code", "")).zfill(6)
        if code in seen:
            continue
        seen.add(code)
        candidates.append({"code": code, "name": item.get("name", code), "source": "跟踪池"})

    return candidates[:MAX_CANDIDATES]


def is_review_run():
    """北京时间 15 点后视为复盘时段"""
    return now_bj().hour >= 15


def is_premarket_run():
    """北京时间 15 点前视为盘前/午前预测时段"""
    return now_bj().hour < 15


def run_today_prediction():
    """盘前：生成今日上涨推荐池"""
    ensure_dirs()
    watch = load_watch_pool()
    df = get_spot_df()
    candidates = build_candidates(df, watch)
    today = now_bj().strftime("%Y-%m-%d")

    print(f"[盘前预测] 候选 {len(candidates)}，目标约 {TARGET_BULLISH} 只")

    lines = [
        f"# 今日上涨推荐池（盘前）{today}",
        "",
        f"生成时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')}（北京时间）",
        f"候选数量：{len(candidates)}",
        f"目标：约 {TARGET_BULLISH} 只",
        f"行情源：{'正常' if df is not None else '失败-降级'}",
        "",
        DISCLAIMER,
        "",
        "---",
        "",
    ]

    all_items, bullish_list = [], []

    for i, item in enumerate(candidates, 1):
        code, name, source = item["code"], item["name"], item["source"]
        print(f"[{i}/{len(candidates)}] {name} {code} {source}")
        data = extract_row(df, code)
        if not data:
            data = {
                "代码": code, "名称": name, "最新价": 0, "涨跌幅": 0,
                "振幅": 0, "量比": 0, "换手率": 0, "市盈率-动态": 0, "市净率": 0,
                "今开": 0, "最高": 0, "最低": 0, "昨收": 0,
            }
            analysis = "【今日判断】中性\n【是否可买】观望\n【建议仓位】0%\n【信心】低\n【核心理由】无行情数据。\n【主要风险】数据缺失"
        else:
            analysis = analyze_one(data)
            time.sleep(0.9)

        fields = parse_fields(analysis)
        lines.append(
            f"""## {data['名称']}（{data['代码']}）

- 来源：{source}
- 参考价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%

{analysis}

---
"""
        )
        rec = {
            "code": data["代码"],
            "name": data["名称"],
            "source": source,
            "price": data["最新价"],
            "change_pct": data["涨跌幅"],
            "judgment": fields["judgment"],
            "buyable": fields["buyable"],
            "position": fields["position"],
            "confidence": fields["confidence"],
            "analysis": analysis,
        }
        all_items.append(rec)
        if fields["judgment"] == "看涨":
            bullish_list.append(rec)

    bullish_list.sort(
        key=lambda x: (
            1 if x["buyable"] == "可考虑" else 0,
            conf_score(x["confidence"]),
            x.get("change_pct", 0),
        ),
        reverse=True,
    )
    bullish_pool = bullish_list[:TARGET_BULLISH]

    # 完整候选分析
    (PRED_DIR / f"{today}-full.md").write_text("\n".join(lines), encoding="utf-8")
    (PRED_DIR / f"{today}-full.json").write_text(
        json.dumps({"date": today, "mode": "premarket", "items": all_items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 今日推荐池（主文件，网页读这个）
    blines = [
        f"# 今日上涨推荐股 {today}",
        "",
        f"共 {len(bullish_pool)} 只（目标 {TARGET_BULLISH}）",
        f"生成时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间（盘前）",
        "",
        "规则：市场候选中筛选【今日判断=看涨】，优先可考虑与高信心，最多 50 只。",
        "验证：当日 18:00 复盘今日实际涨跌。",
        "",
        DISCLAIMER,
        "",
        "| 序号 | 代码 | 名称 | 来源 | 参考价 | 仓位 | 信心 | 可买 |",
        "|------|------|------|------|--------|------|------|------|",
    ]
    for idx, b in enumerate(bullish_pool, 1):
        blines.append(
            f"| {idx} | {b['code']} | {b['name']} | {b['source']} | {b['price']} | {b['position']} | {b['confidence']} | {b['buyable']} |"
        )
    blines.append("")
    for b in bullish_pool:
        blines.append(f"## {b['name']}（{b['code']}）\n\n来源：{b['source']}\n\n{b['analysis']}\n\n---\n")

    (PRED_DIR / f"{today}-today.md").write_text("\n".join(blines), encoding="utf-8")
    (PRED_DIR / f"{today}-today.json").write_text(
        json.dumps(
            {
                "date": today,
                "mode": "premarket",
                "count": len(bullish_pool),
                "items": bullish_pool,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # 兼容旧命令：同步一份 bullish 文件名
    (PRED_DIR / f"{today}-bullish.md").write_text("\n".join(blines), encoding="utf-8")
    (PRED_DIR / f"{today}-bullish.json").write_text(
        json.dumps(
            {"date": today, "mode": "premarket", "count": len(bullish_pool), "items": bullish_pool},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"[盘前] 今日推荐池 {len(bullish_pool)} 只 → {today}-today.md")
    return today


def analyze_failure(name, code, change_pct, old_price, new_price) -> str:
    prompt = f"""今日推荐失败复盘。
股票：{name}（{code}）
盘前推荐：看涨
盘前参考价：{old_price}
今日涨跌幅：{change_pct}%
最新价：{new_price}

输出：
【失败类型】假突破 / 情绪退潮 / 估值压力 / 大盘拖累 / 其他
【可能原因】2句
【以后注意】1句
"""
    return call_llm(prompt, temperature=0.4, max_tokens=350)


def run_same_day_review():
    """18:00：验证「今天」盘前推荐池"""
    ensure_dirs()
    today = now_bj().strftime("%Y-%m-%d")
    path = PRED_DIR / f"{today}-today.json"
    if not path.exists():
        # 兼容旧文件名
        path = PRED_DIR / f"{today}-bullish.json"
    if not path.exists():
        print(f"无今日盘前推荐池，跳过复盘：{path}")
        return

    meta = json.loads(path.read_text(encoding="utf-8"))
    items = meta.get("items", [])
    if not items:
        print("今日推荐池为空")
        return

    print(f"[复盘] 验证今日推荐池 {today}：{len(items)} 只")
    df = get_spot_df()

    correct = total_valid = 0
    details, fails = [], []

    for item in items:
        code, name = item["code"], item["name"]
        old_price = item.get("price", 0)
        data = extract_row(df, code)
        if not data:
            details.append(f"- {name}（{code}）：无收盘数据")
            continue
        change = data["涨跌幅"]
        actual = "上涨" if change > 0 else ("下跌" if change < 0 else "平盘")
        total_valid += 1
        if change > 0:
            correct += 1
            details.append(f"- ✓ {name}（{code}）：看涨 → {actual} {change}%")
        else:
            details.append(f"- ✗ {name}（{code}）：看涨 → {actual} {change}%")
            if GROQ_API_KEY:
                fails.append(
                    f"## {name}（{code}）\n\n实际：{actual} {change}%\n\n"
                    + analyze_failure(name, code, change, old_price, data["最新价"])
                    + "\n\n---\n"
                )
                time.sleep(0.8)

    winrate = (correct / total_valid * 100) if total_valid else 0.0
    report = [
        f"# 今日推荐池复盘 {today}",
        "",
        f"复盘时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
        f"样本：{total_valid}  正确：{correct}  胜率：{winrate:.1f}%",
        "",
        DISCLAIMER,
        "",
        "## 明细",
        "",
    ] + details
    (VERI_DIR / f"{today}.md").write_text("\n".join(report), encoding="utf-8")

    if fails:
        (LEARN_DIR / f"{today}.md").write_text(
            f"# 今日推荐失败学习 {today}\n\n{DISCLAIMER}\n\n" + "\n".join(fails),
            encoding="utf-8",
        )

    line = f"| {today} | {correct} | {total_valid} | {winrate:.1f}% |"
    if not WINRATE_FILE.exists():
        WINRATE_FILE.write_text(
            "# 今日推荐池胜率（盘前预测→当日复盘）\n\n"
            "| 日期 | 正确 | 有效样本 | 胜率 |\n|------|------|----------|------|\n"
            + line + "\n",
            encoding="utf-8",
        )
    else:
        with open(WINRATE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    print(f"[复盘] 完成 胜率 {winrate:.1f}%")


def main():
    print("=" * 50)
    print("盘前预测今日 + 当日复盘")
    print("=" * 50)
    if not GROQ_API_KEY:
        print("错误：未设置 GROQ_API_KEY")
        return
    ensure_dirs()

    mode = os.getenv("JOB_MODE", "").strip().lower()
    # 也可按时间自动判断
    if not mode:
        mode = "review" if is_review_run() else "premarket"

    print(f"当前模式：{mode}  北京时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')}")

    if mode == "review":
        run_same_day_review()
    else:
        run_today_prediction()

    print("\n完成")
    print(DISCLAIMER)


if __name__ == "__main__":
    main()
