#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
双池系统：
- 跟踪池 stock/pool.json（用户持续跟进）
- 次日上涨推荐池 predictions/YYYY-MM-DD-bullish.*（系统每日生成，目标约50只）

调度（北京时间）：
- 12:00 跑一次（中间结果，写入 -noon 文件）
- 18:00 跑一次（最终结果，覆盖正式 bullish 文件）
验证只针对「昨天最终推荐池」。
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

# 目标推荐数量
TARGET_BULLISH = 50
# 送入 LLM 的候选上限（控制耗时与限流）
MAX_CANDIDATES = 90
TOP_GAINERS = 60
TOP_VOLUME = 40

BJ = ZoneInfo("Asia/Shanghai")

DISCLAIMER = """
【重要免责声明】
本系统仅供学习与研究使用，不构成任何投资建议。
「次日上涨推荐池」仅为模型根据公开数据给出的候选名单，不保证次日上涨。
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
        data = json.load(f)
    return data.get("stocks", [])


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
    prompt = f"""对「次日」走势给出判断（用于构建次日上涨候选池）。

股票：{data['名称']}（{data['代码']}）
最新价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%
振幅：{data.get('振幅', 0)}%  量比：{data.get('量比', 0)}  换手率：{data.get('换手率', 0)}%
市盈率(动)：{data.get('市盈率-动态', 0)}  市净率：{data.get('市净率', 0)}
今开/最高/最低/昨收：{data.get('今开', 0)} / {data.get('最高', 0)} / {data.get('最低', 0)} / {data.get('昨收', 0)}

严格格式：
【次日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 5% / 10%
【信心】高 / 中 / 低
【核心理由】2-3句
【主要风险】2点

要求保守；涨幅已大、高位放量、估值极端时不要轻易看涨。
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
    return result


def conf_score(c: str) -> int:
    return {"高": 3, "中": 2, "低": 1}.get(c, 0)


def build_candidates(df, watch_list):
    """市场选股为主，跟踪池仅标记来源，不占用推荐名额逻辑"""
    candidates, seen = [], set()

    if df is None:
        # 无行情时退化为跟踪池，保证任务能跑
        for item in watch_list:
            code = str(item.get("code", "")).zfill(6)
            if code in seen:
                continue
            seen.add(code)
            candidates.append({"code": code, "name": item.get("name", code), "source": "跟踪池"})
        return candidates[:MAX_CANDIDATES]

    # 涨幅候选
    try:
        g = df.sort_values("涨跌幅", ascending=False).head(TOP_GAINERS)
        for _, r in g.iterrows():
            code = str(r["代码"]).zfill(6)
            name = str(r.get("名称", code))
            if code in seen or "ST" in name.upper() or name.startswith("N"):
                continue
            # 排除明显异常涨停堆砌可在后置规则处理
            seen.add(code)
            candidates.append({"code": code, "name": name, "source": "涨幅榜"})
    except Exception as e:
        print("涨幅候选失败", e)

    # 成交额/活跃候选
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

    # 跟踪池补充进分析（便于你在完整报告里看到），但不强制进推荐池
    for item in watch_list:
        code = str(item.get("code", "")).zfill(6)
        if code in seen:
            continue
        seen.add(code)
        candidates.append({"code": code, "name": item.get("name", code), "source": "跟踪池"})

    return candidates[:MAX_CANDIDATES]


def is_final_run():
    """北京时间 15 点后视为晚间最终跑；12 点时段为中间跑"""
    h = now_bj().hour
    return h >= 15


def run_prediction():
    ensure_dirs()
    watch = load_watch_pool()
    df = get_spot_df()
    candidates = build_candidates(df, watch)
    today = now_bj().strftime("%Y-%m-%d")
    final = is_final_run()
    tag = "最终" if final else "午间"

    print(f"[{tag}] 候选 {len(candidates)}，目标推荐约 {TARGET_BULLISH} 只")

    lines = [
        f"# A股日频预测 {today}（{tag}）",
        "",
        f"生成时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')}（北京时间）",
        f"候选数量：{len(candidates)}",
        f"目标推荐池：约 {TARGET_BULLISH} 只",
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
            analysis = "【次日判断】中性\n【是否可买】观望\n【建议仓位】0%\n【信心】低\n【核心理由】无行情数据。\n【主要风险】数据缺失"
        else:
            analysis = analyze_one(data)
            time.sleep(0.9)

        fields = parse_fields(analysis)
        lines.append(
            f"""## {data['名称']}（{data['代码']}）

- 来源：{source}
- 最新价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%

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

    # 排序：可考虑优先，再按信心，取前 TARGET_BULLISH
    bullish_list.sort(
        key=lambda x: (
            1 if x["buyable"] == "可考虑" else 0,
            conf_score(x["confidence"]),
            x.get("change_pct", 0),
        ),
        reverse=True,
    )
    bullish_pool = bullish_list[:TARGET_BULLISH]

    # 完整分析（最终才写正式文件名；午间也写一份带 noon 的）
    (PRED_DIR / f"{today}.md").write_text("\n".join(lines), encoding="utf-8")
    (PRED_DIR / f"{today}.json").write_text(
        json.dumps({"date": today, "tag": tag, "items": all_items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    def write_bullish(path_prefix: str):
        blines = [
            f"# 次日上涨推荐池 {today}（{tag}）",
            "",
            f"共 {len(bullish_pool)} 只（目标 {TARGET_BULLISH}）",
            f"生成时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
            "",
            "规则：从市场候选中筛选【次日判断=看涨】，优先【可考虑】与高信心，最多 50 只。",
            "",
            DISCLAIMER,
            "",
            "| 序号 | 代码 | 名称 | 来源 | 最新价 | 仓位 | 信心 | 可买 |",
            "|------|------|------|------|--------|------|------|------|",
        ]
        for idx, b in enumerate(bullish_pool, 1):
            blines.append(
                f"| {idx} | {b['code']} | {b['name']} | {b['source']} | {b['price']} | {b['position']} | {b['confidence']} | {b['buyable']} |"
            )
        blines.append("")
        for b in bullish_pool:
            blines.append(f"## {b['name']}（{b['code']}）\n\n来源：{b['source']}\n\n{b['analysis']}\n\n---\n")

        (PRED_DIR / f"{path_prefix}.md").write_text("\n".join(blines), encoding="utf-8")
        (PRED_DIR / f"{path_prefix}.json").write_text(
            json.dumps(
                {
                    "date": today,
                    "tag": tag,
                    "final": final,
                    "count": len(bullish_pool),
                    "items": bullish_pool,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    if final:
        write_bullish(f"{today}-bullish")  # 最终结果
    else:
        write_bullish(f"{today}-bullish-noon")  # 午间中间结果
        # 若当天还没有最终文件，先用午间结果占位，方便网页查看
        if not (PRED_DIR / f"{today}-bullish.json").exists():
            write_bullish(f"{today}-bullish")

    print(f"[{tag}] 推荐池写入 {len(bullish_pool)} 只")
    return today, final


def analyze_failure(name, code, change_pct, old_price, new_price) -> str:
    prompt = f"""推荐池失败复盘。
股票：{name}（{code}）
昨日推荐：看涨
昨参考价：{old_price}
今日涨跌幅：{change_pct}%
今日价：{new_price}

输出：
【失败类型】假突破 / 情绪退潮 / 估值压力 / 大盘拖累 / 其他
【可能原因】2句
【以后注意】1句
"""
    return call_llm(prompt, temperature=0.4, max_tokens=350)


def run_verification():
    """只验证昨天「最终」推荐池"""
    ensure_dirs()
    yesterday = (now_bj() - timedelta(days=1)).strftime("%Y-%m-%d")
    path = PRED_DIR / f"{yesterday}-bullish.json"
    if not path.exists():
        print(f"无昨天最终推荐池 {path}，跳过验证")
        return

    meta = json.loads(path.read_text(encoding="utf-8"))
    items = meta.get("items", [])
    if not items:
        print("昨天推荐池为空")
        return

    print(f"验证昨天最终推荐池 {yesterday}：{len(items)} 只")
    df = get_spot_df()

    correct = total_valid = 0
    details, fails = [], []

    for item in items:
        code, name = item["code"], item["name"]
        old_price = item.get("price", 0)
        data = extract_row(df, code)
        if not data:
            details.append(f"- {name}（{code}）：无今日数据")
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
        f"# 最终推荐池验证 {yesterday}",
        "",
        f"验证时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
        f"样本：{total_valid}  正确：{correct}  胜率：{winrate:.1f}%",
        "",
        DISCLAIMER,
        "",
        "## 明细",
        "",
    ] + details
    (VERI_DIR / f"{yesterday}.md").write_text("\n".join(report), encoding="utf-8")

    if fails:
        (LEARN_DIR / f"{yesterday}.md").write_text(
            f"# 推荐池失败学习 {yesterday}\n\n{DISCLAIMER}\n\n" + "\n".join(fails),
            encoding="utf-8",
        )

    line = f"| {yesterday} | {correct} | {total_valid} | {winrate:.1f}% |"
    if not WINRATE_FILE.exists():
        WINRATE_FILE.write_text(
            "# 最终推荐池胜率\n\n| 日期 | 正确 | 有效样本 | 胜率 |\n|------|------|----------|------|\n" + line + "\n",
            encoding="utf-8",
        )
    else:
        with open(WINRATE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    print(f"验证完成 胜率 {winrate:.1f}%")


def main():
    print("=" * 50)
    print("次日上涨推荐池（目标50）+ 跟踪池独立")
    print("=" * 50)
    if not GROQ_API_KEY:
        print("错误：未设置 GROQ_API_KEY")
        return
    ensure_dirs()

    # 晚间最终跑时先验证昨天最终池；午间也可尝试验证（有文件才执行）
    print("\n>>> 验证昨天最终推荐池")
    try:
        run_verification()
    except Exception as e:
        print("验证异常（继续）：", e)

    print("\n>>> 生成今日推荐池")
    run_prediction()
    print("\n完成")
    print(DISCLAIMER)


if __name__ == "__main__":
    main()
