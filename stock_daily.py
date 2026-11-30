#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A股日频批量预测脚本（第1阶段）
功能：
1. 读取 stock/pool.json 固定股票池
2. 获取最新行情（AkShare）
3. 调用 Groq 生成次日判断（看涨/中性/看跌 + 仓位 + 理由 + 风险）
4. 写入 stock/predictions/YYYY-MM-DD.md
5. 若存在昨天预测，则自动验证并写入 stock/verifications/
6. 更新简单胜率 stock/stats/winrate.md

使用前请设置环境变量：
  export GROQ_API_KEY="gsk_你的key"

运行：
  python stock_daily.py
"""

import os
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import akshare as ak
from openai import OpenAI

# ==================== 配置 ====================
BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = BASE_DIR / "stock"
POOL_FILE = STOCK_DIR / "pool.json"
PRED_DIR = STOCK_DIR / "predictions"
VERI_DIR = STOCK_DIR / "verifications"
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

# ==================== 工具函数 ====================

def ensure_dirs():
    for d in [PRED_DIR, VERI_DIR, STATS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def load_pool():
    if not POOL_FILE.exists():
        raise FileNotFoundError(f"未找到股票池文件：{POOL_FILE}")
    with open(POOL_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("stocks", [])


def get_spot_data():
    """获取A股实时行情快照"""
    print("正在获取A股实时行情...")
    df = ak.stock_zh_a_spot_em()
    # 统一代码为字符串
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
        "涨跌额": f("涨跌额"),
        "成交量": f("成交量"),
        "成交额": f("成交额"),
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


def call_llm(data: dict) -> str:
    """调用 Groq 生成结构化判断"""
    if not GROQ_API_KEY:
        return "【错误】未设置 GROQ_API_KEY"

    client = OpenAI(api_key=GROQ_API_KEY, base_url=GROQ_BASE_URL)

    prompt = f"""你是一个谨慎的A股短线研究助手。请根据以下数据，对「次日」走势给出判断。

股票：{data['名称']}（{data['代码']}）
最新价：{data['最新价']}
涨跌幅：{data['涨跌幅']}%
振幅：{data['振幅']}%
量比：{data['量比']}
换手率：{data['换手率']}%
市盈率(动)：{data['市盈率-动态']}
市净率：{data['市净率']}
今开/最高/最低/昨收：{data['今开']} / {data['最高']} / {data['最低']} / {data['昨收']}

请严格按以下格式输出，不要增加其他内容：

【次日判断】看涨 / 中性 / 看跌
【信心】高 / 中 / 低
【建议仓位】0% / 5% / 10%（只能选其一）
【核心理由】2-3句话，结合涨跌、量能、估值等
【主要风险】列出2点主要风险

要求：
1. 必须保守，涨幅已经较大、估值明显偏高、量能异常时倾向中性或看跌
2. 不要预测具体点位
3. 不要输出与格式无关的内容
"""

    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": "你是谨慎的A股分析助手，严格遵守输出格式。"},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=600
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"【分析失败】{e}"


def parse_judgment(text: str) -> str:
    """从LLM输出中提取次日判断"""
    for line in text.splitlines():
        if "次日判断" in line:
            if "看涨" in line:
                return "看涨"
            if "看跌" in line:
                return "看跌"
            if "中性" in line:
                return "中性"
    return "未知"


# ==================== 预测 ====================

def run_prediction():
    ensure_dirs()
    stocks = load_pool()
    print(f"股票池数量：{len(stocks)}")

    try:
        df = get_spot_data()
    except Exception as e:
        print(f"获取行情失败：{e}")
        return None

    today = datetime.now().strftime("%Y-%m-%d")
    lines = [
        f"# A股日频预测 {today}",
        "",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"股票池数量：{len(stocks)}",
        "",
        DISCLAIMER,
        "",
        "---",
        ""
    ]

    results = []  # 用于后续验证

    for i, item in enumerate(stocks, 1):
        code = str(item.get("code", "")).zfill(6)
        name = item.get("name", "")
        print(f"[{i}/{len(stocks)}] 分析 {name}（{code}）...")

        data = extract_row(df, code)
        if not data:
            block = f"## {name}（{code}）\n\n未获取到行情数据\n\n---\n"
            lines.append(block)
            continue

        analysis = call_llm(data)
        judgment = parse_judgment(analysis)

        block = f"""## {data['名称']}（{data['代码']}）

- 最新价：{data['最新价']}
- 涨跌幅：{data['涨跌幅']}%
- 量比：{data['量比']}  换手率：{data['换手率']}%

{analysis}

---
"""
        lines.append(block)
        results.append({
            "code": data["代码"],
            "name": data["名称"],
            "judgment": judgment,
            "price": data["最新价"]
        })

        # 避免请求过快
        time.sleep(1.2)

    # 写入预测文件
    pred_file = PRED_DIR / f"{today}.md"
    with open(pred_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    # 同时保存结构化结果，方便验证
    meta_file = PRED_DIR / f"{today}.json"
    with open(meta_file, "w", encoding="utf-8") as f:
        json.dump({
            "date": today,
            "generated_at": datetime.now().isoformat(),
            "items": results
        }, f, ensure_ascii=False, indent=2)

    print(f"\n预测已写入：{pred_file}")
    return today, results


# ==================== 验证 ====================

def run_verification():
    """验证昨天的预测"""
    ensure_dirs()
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    meta_file = PRED_DIR / f"{yesterday}.json"

    if not meta_file.exists():
        print(f"没有找到昨天的预测文件：{meta_file}，跳过验证")
        return

    with open(meta_file, "r", encoding="utf-8") as f:
        meta = json.load(f)

    items = meta.get("items", [])
    if not items:
        print("昨天预测为空，跳过验证")
        return

    print(f"开始验证 {yesterday} 的预测（共 {len(items)} 只）...")

    try:
        df = get_spot_data()
    except Exception as e:
        print(f"获取行情失败，无法验证：{e}")
        return

    correct = 0
    total_valid = 0
    details = []

    for item in items:
        code = item["code"]
        name = item["name"]
        judgment = item.get("judgment", "未知")
        old_price = item.get("price", 0)

        data = extract_row(df, code)
        if not data:
            details.append(f"- {name}（{code}）：无法获取今日数据")
            continue

        change = data["涨跌幅"]
        actual = "上涨" if change > 0 else ("下跌" if change < 0 else "平盘")

        # 简单判定：看涨且实际上涨 → 正确；看跌且实际下跌 → 正确
        hit = False
        if judgment == "看涨" and change > 0:
            hit = True
        elif judgment == "看跌" and change < 0:
            hit = True
        elif judgment == "中性":
            # 中性暂不计入胜率
            details.append(f"- {name}（{code}）：预测中性，今日{actual}（{change}%），不计入胜率")
            continue

        total_valid += 1
        if hit:
            correct += 1

        status = "✓" if hit else "✗"
        details.append(
            f"- {status} {name}（{code}）：预测【{judgment}】，今日{actual} {change}% "
            f"（昨收参考价 {old_price} → 最新 {data['最新价']}）"
        )

    winrate = (correct / total_valid * 100) if total_valid > 0 else 0.0

    report = [
        f"# 预测验证 {yesterday}",
        "",
        f"验证时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"有效样本：{total_valid}",
        f"正确数：{correct}",
        f"胜率：{winrate:.1f}%",
        "",
        DISCLAIMER,
        "",
        "## 明细",
        ""
    ] + details

    veri_file = VERI_DIR / f"{yesterday}.md"
    with open(veri_file, "w", encoding="utf-8") as f:
        f.write("\n".join(report))

    print(f"验证完成，胜率 {winrate:.1f}% ，结果写入：{veri_file}")

    # 更新总胜率文件
    update_winrate(yesterday, correct, total_valid, winrate)


def update_winrate(date_str, correct, total, winrate):
    ensure_dirs()
    history = []
    if WINRATE_FILE.exists():
        with open(WINRATE_FILE, "r", encoding="utf-8") as f:
            content = f.read()
        # 简单追加，不做复杂解析
        history.append(content)

    line = f"| {date_str} | {correct} | {total} | {winrate:.1f}% |"
    header = """# 胜率统计

| 日期 | 正确 | 有效样本 | 胜率 |
|------|------|----------|------|
"""
    if not WINRATE_FILE.exists():
        with open(WINRATE_FILE, "w", encoding="utf-8") as f:
            f.write(header + line + "\n")
    else:
        with open(WINRATE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    print(f"已更新胜率统计：{WINRATE_FILE}")


# ==================== 主入口 ====================

def main():
    print("=" * 60)
    print("A股日频预测系统（第1阶段）")
    print("=" * 60)

    if not GROQ_API_KEY:
        print("错误：请先设置环境变量 GROQ_API_KEY")
        print("例如：export GROQ_API_KEY='gsk_你的key'")
        return

    ensure_dirs()

    # 1. 先验证昨天（如果有）
    print("\n>>> 步骤1：验证昨天预测")
    run_verification()

    # 2. 生成今天预测
    print("\n>>> 步骤2：生成今日预测")
    run_prediction()

    print("\n全部完成。请查看 stock/predictions/ 和 stock/verifications/ 目录。")
    print(DISCLAIMER)


if __name__ == "__main__":
    main()
