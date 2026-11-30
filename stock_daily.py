#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A股日频预测系统（云端版）
- 读取 stock/pool.json
- 生成完整预测 + 「次日看涨推荐池」
- 验证昨天预测，对失败案例做原因分析并写入学习记录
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

DISCLAIMER = """
【重要免责声明】
本系统仅供学习与研究使用，不构成任何投资建议。
预测存在高度不确定性，历史胜率不代表未来表现。
股市有风险，投资需谨慎。请独立判断并自行承担一切后果。
"""


def ensure_dirs():
    for d in [PRED_DIR, VERI_DIR, LEARN_DIR, STATS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def load_pool():
    if not POOL_FILE.exists():
        raise FileNotFoundError(f"未找到股票池：{POOL_FILE}")
    with open(POOL_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("stocks", [])


def get_spot_data():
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
                {"role": "user", "content": prompt}
            ],
            temperature=temperature,
            max_tokens=max_tokens
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"【分析失败】{e}"


def analyze_one(data: dict) -> str:
    prompt = f"""根据以下数据，对「次日」走势给出判断。

股票：{data['名称']}（{data['代码']}）
最新价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%
振幅：{data['振幅']}%  量比：{data['量比']}  换手率：{data['换手率']}%
市盈率(动)：{data['市盈率-动态']}  市净率：{data['市净率']}
今开/最高/最低/昨收：{data['今开']} / {data['最高']} / {data['最低']} / {data['昨收']}

严格按以下格式输出：

【次日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 5% / 10%
【信心】高 / 中 / 低
【核心理由】2-3句话
【主要风险】2点风险

要求：保守，涨幅已大、估值偏高、量能异常时倾向观望或不建议。不要预测具体点位。
"""
    return call_llm(prompt)


def parse_fields(text: str) -> dict:
    result = {
        "judgment": "未知",
        "buyable": "观望",
        "position": "0%",
        "confidence": "低"
    }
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
            for p in ["10%", "5%", "0%"]:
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


def run_prediction():
    ensure_dirs()
    stocks = load_pool()
    print(f"股票池数量：{len(stocks)}")
    df = get_spot_data()
    today = datetime.now().strftime("%Y-%m-%d")

    lines = [
        f"# A股日频预测 {today}",
        "",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"跟踪池数量：{len(stocks)}",
        "",
        DISCLAIMER,
        "",
        "---",
        ""
    ]

    all_items = []
    bullish_pool = []

    for i, item in enumerate(stocks, 1):
        code = str(item.get("code", "")).zfill(6)
        name = item.get("name", "")
        print(f"[{i}/{len(stocks)}] {name}（{code}）")

        data = extract_row(df, code)
        if not data:
            lines.append(f"## {name}（{code}）\n\n未获取到行情\n\n---\n")
            continue

        analysis = analyze_one(data)
        fields = parse_fields(analysis)

        block = f"""## {data['名称']}（{data['代码']}）

- 最新价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%
- 量比：{data['量比']}  换手率：{data['换手率']}%

{analysis}

---
"""
        lines.append(block)

        rec = {
            "code": data["代码"],
            "name": data["名称"],
            "price": data["最新价"],
            "change_pct": data["涨跌幅"],
            "judgment": fields["judgment"],
            "buyable": fields["buyable"],
            "position": fields["position"],
            "confidence": fields["confidence"],
            "analysis": analysis
        }
        all_items.append(rec)

        # 只把「看涨 + 可考虑」的放入次日推荐池
        if fields["judgment"] == "看涨" and fields["buyable"] == "可考虑":
            bullish_pool.append(rec)

        time.sleep(1.2)

    # 完整预测报告
    pred_md = PRED_DIR / f"{today}.md"
    with open(pred_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    # 结构化全量
    with open(PRED_DIR / f"{today}.json", "w", encoding="utf-8") as f:
        json.dump({"date": today, "items": all_items}, f, ensure_ascii=False, indent=2)

    # 次日看涨推荐池（核心产出）
    bullish_md_lines = [
        f"# 次日看涨推荐池 {today}",
        "",
        f"共 {len(bullish_pool)} 只（从跟踪池中筛选）",
        "",
        DISCLAIMER,
        "",
        "| 代码 | 名称 | 最新价 | 建议仓位 | 信心 |",
        "|------|------|--------|----------|------|"
    ]
    for b in bullish_pool:
        bullish_md_lines.append(
            f"| {b['code']} | {b['name']} | {b['price']} | {b['position']} | {b['confidence']} |"
        )
    bullish_md_lines.append("")
    for b in bullish_pool:
        bullish_md_lines.append(f"## {b['name']}（{b['code']}）\n\n{b['analysis']}\n\n---\n")

    with open(PRED_DIR / f"{today}-bullish.md", "w", encoding="utf-8") as f:
        f.write("\n".join(bullish_md_lines))

    with open(PRED_DIR / f"{today}-bullish.json", "w", encoding="utf-8") as f:
        json.dump({"date": today, "count": len(bullish_pool), "items": bullish_pool}, f, ensure_ascii=False, indent=2)

    print(f"预测完成。看涨推荐池：{len(bullish_pool)} 只")
    print(f"文件：{pred_md}")
    return today, all_items


def analyze_failure(name, code, judgment, change_pct, old_price, new_price) -> str:
    """对预测失败的案例做简单复盘"""
    prompt = f"""以下是一次失败的次日预测，请做简短复盘（学习用）。

股票：{name}（{code}）
昨日判断：{judgment}
昨日参考价：{old_price}
今日涨跌幅：{change_pct}%
今日最新价：{new_price}

请输出：
【失败类型】假突破 / 情绪退潮 / 估值压力 / 大盘拖累 / 其他
【可能原因】2句话
【以后注意】1句话修订建议

只输出以上格式，不要其他内容。
"""
    return call_llm(prompt, temperature=0.4, max_tokens=400)


def run_verification():
    ensure_dirs()
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    meta_file = PRED_DIR / f"{yesterday}.json"
    if not meta_file.exists():
        print(f"无昨天预测文件，跳过验证：{meta_file}")
        return

    with open(meta_file, "r", encoding="utf-8") as f:
        meta = json.load(f)
    items = meta.get("items", [])
    if not items:
        return

    print(f"验证 {yesterday} ，共 {len(items)} 只")
    df = get_spot_data()

    correct = 0
    total_valid = 0
    details = []
    fail_learnings = []

    for item in items:
        code = item["code"]
        name = item["name"]
        judgment = item.get("judgment", "未知")
        old_price = item.get("price", 0)

        data = extract_row(df, code)
        if not data:
            details.append(f"- {name}（{code}）：无今日数据")
            continue

        change = data["涨跌幅"]
        actual = "上涨" if change > 0 else ("下跌" if change < 0 else "平盘")

        if judgment == "中性":
            details.append(f"- {name}（{code}）：预测中性，今日{actual} {change}%，不计入胜率")
            continue

        total_valid += 1
        hit = (judgment == "看涨" and change > 0) or (judgment == "看跌" and change < 0)
        if hit:
            correct += 1
            details.append(f"- ✓ {name}（{code}）：预测【{judgment}】，今日{actual} {change}%")
        else:
            details.append(f"- ✗ {name}（{code}）：预测【{judgment}】，今日{actual} {change}%")
            # 失败学习
            learning = analyze_failure(name, code, judgment, change, old_price, data["最新价"])
            fail_learnings.append(f"## {name}（{code}）\n\n预测：{judgment} → 实际：{actual} {change}%\n\n{learning}\n\n---\n")
            time.sleep(1.0)

    winrate = (correct / total_valid * 100) if total_valid > 0 else 0.0

    report = [
        f"# 预测验证 {yesterday}",
        "",
        f"验证时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"有效样本：{total_valid}  正确：{correct}  胜率：{winrate:.1f}%",
        "",
        DISCLAIMER,
        "",
        "## 明细",
        ""
    ] + details

    with open(VERI_DIR / f"{yesterday}.md", "w", encoding="utf-8") as f:
        f.write("\n".join(report))

    if fail_learnings:
        learn_content = [
            f"# 失败预测学习 {yesterday}",
            "",
            "对预测错误的案例做复盘，用于后续规则修订。",
            "",
            DISCLAIMER,
            ""
        ] + fail_learnings
        with open(LEARN_DIR / f"{yesterday}.md", "w", encoding="utf-8") as f:
            f.write("\n".join(learn_content))
        print(f"失败学习已写入 learning/{yesterday}.md")

    # 更新胜率
    line = f"| {yesterday} | {correct} | {total_valid} | {winrate:.1f}% |"
    if not WINRATE_FILE.exists():
        WINRATE_FILE.write_text(
            "# 胜率统计\n\n| 日期 | 正确 | 有效样本 | 胜率 |\n|------|------|----------|------|\n" + line + "\n",
            encoding="utf-8"
        )
    else:
        with open(WINRATE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    print(f"验证完成，胜率 {winrate:.1f}%")


def main():
    print("=" * 50)
    print("A股日频预测（云端）")
    print("=" * 50)
    if not GROQ_API_KEY:
        print("错误：请设置 GROQ_API_KEY")
        return
    ensure_dirs()
    print("\n>>> 验证昨天")
    run_verification()
    print("\n>>> 生成今日预测 + 看涨推荐池")
    run_prediction()
    print("\n完成")
    print(DISCLAIMER)


if __name__ == "__main__":
    main()
