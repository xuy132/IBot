#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
双池结构：
1) 跟踪池 stock/pool.json     —— 用户持续跟进
2) 次日上涨推荐池 predictions/YYYY-MM-DD-bullish.*  —— 系统每日生成

流程：
- 验证昨天「推荐池」的对错，失败案例写入 learning/
- 从「跟踪池 + 市场活跃/涨幅候选」生成今日完整分析
- 筛出「看涨 + 可考虑」写入次日上涨推荐池
"""

import os
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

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

# 每天最多深度分析多少只（控制 Actions 时间与 API 消耗）
MAX_ANALYZE = 35
# 市场候选：取涨幅榜前多少只参与候选
TOP_GAINERS = 25

DISCLAIMER = """
【重要免责声明】
本系统仅供学习与研究使用，不构成任何投资建议。
预测存在高度不确定性，历史胜率不代表未来表现。
股市有风险，投资需谨慎。请独立判断并自行承担一切后果。
"""


def ensure_dirs():
    for d in [PRED_DIR, VERI_DIR, LEARN_DIR, STATS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def load_watch_pool():
    """用户跟踪池"""
    if not POOL_FILE.exists():
        return []
    with open(POOL_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("stocks", [])


def get_spot_df():
    print("获取A股实时行情...")
    df = ak.stock_zh_a_spot_em()
    df["代码"] = df["代码"].astype(str).str.zfill(6)
    return df


def extract_row(df, code: str):
    code = str(code).zfill(6)
    row = df[df["代码"] == code]
    if row.empty:
        return None
    r = row.iloc[0]

    def f(key, default=0.0):
        try:
            val = r.get(key, default)
            return float(val) if val is not None and val == val else default
        except Exception:
            return default

    return {
        "代码": code,
        "名称": str(r.get("名称", "")),
        "最新价": f("最新价"),
        "涨跌幅": f("涨跌幅"),
        "振幅": f("振幅"),
        "最高": f("最高"),
        "最低": f("最低"),
        "今开": f("今开"),
        "昨收": f("昨收"),
        "量比": f("量比"),
        "换手率": f("换手率"),
        "市盈率-动态": f("市盈率-动态"),
        "市净率": f("市净率"),
    }


def call_llm(prompt: str, temperature=0.3, max_tokens=700) -> str:
    if not GROQ_API_KEY:
        return "【错误】未设置 GROQ_API_KEY"
    client = OpenAI(api_key=GROQ_API_KEY, base_url=GROQ_BASE_URL)
    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": "你是谨慎的A股研究助手，严格按要求格式输出。"},
                {"role": "user", "content": prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"【分析失败】{e}"


def analyze_one(data: dict) -> str:
    prompt = f"""根据数据对「次日」给出判断。

股票：{data['名称']}（{data['代码']}）
最新价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%
振幅：{data['振幅']}%  量比：{data['量比']}  换手率：{data['换手率']}%
市盈率(动)：{data['市盈率-动态']}  市净率：{data['市净率']}
今开/最高/最低/昨收：{data['今开']} / {data['最高']} / {data['最低']} / {data['昨收']}

严格格式：
【次日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 5% / 10%
【信心】高 / 中 / 低
【核心理由】2-3句
【主要风险】2点

要求：保守；涨幅已大、估值偏高、量能异常时倾向观望或不建议。不要预测点位。
"""
    return call_llm(prompt)


def parse_fields(text: str) -> dict:
    result = {"judgment": "未知", "buyable": "观望", "position": "0%", "confidence": "低"}
    for line in text.splitlines():
        if "次日判断" in line:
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
            else:
                result["confidence"] = "低"
    return result


def build_candidates(df, watch_list):
    """
    候选 = 用户跟踪池 ∪ 市场涨幅靠前（系统自己找）
    去重后限制数量，优先保留跟踪池
    """
    candidates = []
    seen = set()

    # 1. 跟踪池优先
    for item in watch_list:
        code = str(item.get("code", "")).zfill(6)
        if code in seen:
            continue
        seen.add(code)
        candidates.append({"code": code, "name": item.get("name", code), "source": "跟踪池"})

    # 2. 市场涨幅榜（排除ST、涨幅过大可能已透支的可在分析里处理）
    try:
        gainers = df.sort_values("涨跌幅", ascending=False).head(TOP_GAINERS)
        for _, r in gainers.iterrows():
            code = str(r["代码"]).zfill(6)
            name = str(r["名称"])
            if code in seen:
                continue
            if "ST" in name.upper():
                continue
            seen.add(code)
            candidates.append({"code": code, "name": name, "source": "市场候选"})
            if len(candidates) >= MAX_ANALYZE:
                break
    except Exception as e:
        print(f"构建市场候选失败：{e}")

    return candidates[:MAX_ANALYZE]


def run_prediction():
    ensure_dirs()
    watch = load_watch_pool()
    df = get_spot_df()
    candidates = build_candidates(df, watch)
    today = datetime.now().strftime("%Y-%m-%d")

    print(f"跟踪池 {len(watch)} 只，今日待分析候选 {len(candidates)} 只")

    lines = [
        f"# A股日频预测 {today}",
        "",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"用户跟踪池：{len(watch)} 只",
        f"今日分析候选：{len(candidates)} 只（跟踪池 + 市场涨幅候选）",
        "",
        DISCLAIMER,
        "",
        "---",
        "",
    ]

    all_items = []
    bullish_pool = []

    for i, item in enumerate(candidates, 1):
        code, name, source = item["code"], item["name"], item["source"]
        print(f"[{i}/{len(candidates)}] {name}（{code}）来源={source}")

        data = extract_row(df, code)
        if not data:
            lines.append(f"## {name}（{code}）\n\n无行情\n\n---\n")
            continue

        analysis = analyze_one(data)
        fields = parse_fields(analysis)

        lines.append(
            f"""## {data['名称']}（{data['代码']}）

- 来源：{source}
- 最新价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%
- 量比：{data['量比']}  换手率：{data['换手率']}%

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

        # 次日上涨推荐池条件：看涨 + 可考虑
        if fields["judgment"] == "看涨" and fields["buyable"] == "可考虑":
            bullish_pool.append(rec)

        time.sleep(1.1)

    # 完整预测
    (PRED_DIR / f"{today}.md").write_text("\n".join(lines), encoding="utf-8")
    (PRED_DIR / f"{today}.json").write_text(
        json.dumps({"date": today, "items": all_items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # ===== 次日上涨推荐池（核心产出，独立于跟踪池）=====
    bullish_lines = [
        f"# 次日上涨推荐池 {today}",
        "",
        f"共 {len(bullish_pool)} 只",
        "",
        "说明：本池由系统从「跟踪池 + 市场候选」中筛选，条件为【次日判断=看涨】且【是否可买=可考虑】。",
        "",
        DISCLAIMER,
        "",
        "| 代码 | 名称 | 来源 | 最新价 | 建议仓位 | 信心 |",
        "|------|------|------|--------|----------|------|",
    ]
    for b in bullish_pool:
        bullish_lines.append(
            f"| {b['code']} | {b['name']} | {b['source']} | {b['price']} | {b['position']} | {b['confidence']} |"
        )
    bullish_lines.append("")
    for b in bullish_pool:
        bullish_lines.append(f"## {b['name']}（{b['code']}）\n\n来源：{b['source']}\n\n{b['analysis']}\n\n---\n")

    (PRED_DIR / f"{today}-bullish.md").write_text("\n".join(bullish_lines), encoding="utf-8")
    (PRED_DIR / f"{today}-bullish.json").write_text(
        json.dumps(
            {"date": today, "count": len(bullish_pool), "items": bullish_pool},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"次日上涨推荐池：{len(bullish_pool)} 只 → predictions/{today}-bullish.md")
    return today


def analyze_failure(name, code, judgment, change_pct, old_price, new_price) -> str:
    prompt = f"""失败预测复盘（学习用）。

股票：{name}（{code}）
昨日判断：{judgment}
昨日参考价：{old_price}
今日涨跌幅：{change_pct}%
今日价：{new_price}

输出：
【失败类型】假突破 / 情绪退潮 / 估值压力 / 大盘拖累 / 其他
【可能原因】2句
【以后注意】1句修订建议
"""
    return call_llm(prompt, temperature=0.4, max_tokens=400)


def run_verification():
    """专门验证「昨天的次日上涨推荐池」；若无 bullish 文件则回退验证全量预测"""
    ensure_dirs()
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    bullish_file = PRED_DIR / f"{yesterday}-bullish.json"
    full_file = PRED_DIR / f"{yesterday}.json"

    if bullish_file.exists():
        meta = json.loads(bullish_file.read_text(encoding="utf-8"))
        items = meta.get("items", [])
        pool_name = "次日上涨推荐池"
    elif full_file.exists():
        meta = json.loads(full_file.read_text(encoding="utf-8"))
        items = [x for x in meta.get("items", []) if x.get("judgment") == "看涨"]
        pool_name = "全量预测中的看涨项"
    else:
        print(f"无昨天预测文件，跳过验证")
        return

    if not items:
        print("昨天推荐池为空，跳过验证")
        return

    print(f"验证 {yesterday} {pool_name}，共 {len(items)} 只")
    df = get_spot_df()

    correct = total_valid = 0
    details = []
    fail_learnings = []

    for item in items:
        code, name = item["code"], item["name"]
        judgment = item.get("judgment", "看涨")
        old_price = item.get("price", 0)
        data = extract_row(df, code)
        if not data:
            details.append(f"- {name}（{code}）：无今日数据")
            continue

        change = data["涨跌幅"]
        actual = "上涨" if change > 0 else ("下跌" if change < 0 else "平盘")
        total_valid += 1
        hit = change > 0  # 推荐池预期上涨
        if hit:
            correct += 1
            details.append(f"- ✓ {name}（{code}）：推荐看涨，今日{actual} {change}%")
        else:
            details.append(f"- ✗ {name}（{code}）：推荐看涨，今日{actual} {change}%")
            learning = analyze_failure(name, code, judgment, change, old_price, data["最新价"])
            fail_learnings.append(
                f"## {name}（{code}）\n\n推荐：看涨 → 实际：{actual} {change}%\n\n{learning}\n\n---\n"
            )
            time.sleep(1.0)

    winrate = (correct / total_valid * 100) if total_valid else 0.0
    report = [
        f"# 推荐池验证 {yesterday}",
        "",
        f"验证对象：{pool_name}",
        f"验证时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"有效样本：{total_valid}  正确：{correct}  胜率：{winrate:.1f}%",
        "",
        DISCLAIMER,
        "",
        "## 明细",
        "",
    ] + details

    (VERI_DIR / f"{yesterday}.md").write_text("\n".join(report), encoding="utf-8")

    if fail_learnings:
        learn = [
            f"# 推荐池失败学习 {yesterday}",
            "",
            "针对「次日上涨推荐池」中预测错误的复盘，用于后续修订。",
            "",
            DISCLAIMER,
            "",
        ] + fail_learnings
        (LEARN_DIR / f"{yesterday}.md").write_text("\n".join(learn), encoding="utf-8")
        print(f"失败学习 → learning/{yesterday}.md")

    line = f"| {yesterday} | {correct} | {total_valid} | {winrate:.1f}% |"
    if not WINRATE_FILE.exists():
        WINRATE_FILE.write_text(
            "# 推荐池胜率统计\n\n| 日期 | 正确 | 有效样本 | 胜率 |\n|------|------|----------|------|\n"
            + line
            + "\n",
            encoding="utf-8",
        )
    else:
        with open(WINRATE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    print(f"验证完成，胜率 {winrate:.1f}%")


def main():
    print("=" * 50)
    print("双池：跟踪池 + 次日上涨推荐池")
    print("=" * 50)
    if not GROQ_API_KEY:
        print("错误：请设置 GROQ_API_KEY")
        return
    ensure_dirs()
    print("\n>>> 1. 验证昨天【次日上涨推荐池】")
    run_verification()
    print("\n>>> 2. 生成今日分析 + 【次日上涨推荐池】")
    run_prediction()
    print("\n完成")
    print(DISCLAIMER)


if __name__ == "__main__":
    main()
