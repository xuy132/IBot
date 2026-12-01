#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘前机制 + 量化初筛 + LLM精筛

- 跟踪池：stock/pool.json（用户持续跟进）
- 今日推荐池：predictions/YYYY-MM-DD-today.*（目标约50只）

JOB_MODE=premarket  盘前：量化初筛 → LLM精筛 → 不足才量化补齐
JOB_MODE=review     收盘后：验证【今天】盘前推荐池

环境变量：
  GROQ_API_KEY   必填
  GROQ_MODEL     可选，默认自动尝试可用模型
  JOB_MODE       premarket / review
"""

import os
import sys
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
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
SPOT_CACHE = STOCK_DIR / "spot_cache.parquet"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"

# 优先用环境变量；否则按顺序尝试（解决模型名 400）
MODEL_CANDIDATES = [
    m.strip() for m in os.getenv(
        "GROQ_MODEL",
        "llama-3.3-70b-versatile,llama-3.1-8b-instant,openai/gpt-oss-20b,llama-3.1-70b-versatile"
    ).split(",") if m.strip()
]

TARGET_BULLISH = 50
QUANT_TOP_N = 80          # 送进 LLM 的上限（控制耗时）
MIN_AMOUNT = 3e7
BJ = ZoneInfo("Asia/Shanghai")

DISCLAIMER = """
【重要免责声明】
本系统仅供学习与研究使用，不构成任何投资建议。
「今日上涨推荐池」仅为公开数据与模型给出的候选，不保证当日上涨。
股市有风险，投资需谨慎。请独立判断并自行承担一切后果。
"""

# 运行时选定的模型
ACTIVE_MODEL = None
LLM_OK = 0
LLM_FAIL = 0
LLM_FIRST_ERROR = ""


def log(msg: str):
    print(msg, flush=True)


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
    sources = []
    # 兼容不同 akshare 版本函数名
    if hasattr(ak, "stock_zh_a_spot_sina"):
        sources.append(("新浪", ak.stock_zh_a_spot_sina))
    if hasattr(ak, "stock_zh_a_spot"):
        sources.append(("新浪spot", ak.stock_zh_a_spot))
    if hasattr(ak, "stock_zh_a_spot_em"):
        sources.append(("东财", ak.stock_zh_a_spot_em))

    errors = []
    for name, func in sources:
        for attempt in range(3):
            try:
                log(f"{name}行情 第{attempt + 1}次...")
                df = _normalize_df(func())
                if df is not None and len(df) > 2000:
                    log(f"{name}成功 {len(df)} 条")
                    try:
                        df.to_parquet(SPOT_CACHE)
                    except Exception as e:
                        log(f"写缓存失败（忽略）: {e}")
                    return df
            except Exception as e:
                err = str(e)
                errors.append(f"{name}-{attempt + 1}: {err}")
                log(f"{name}失败: {err}")
                if "限流" in err or "断开了连接" in err:
                    time.sleep(20 + attempt * 10)
                else:
                    time.sleep(3 + attempt * 2)

    if SPOT_CACHE.exists():
        try:
            df = pd.read_parquet(SPOT_CACHE)
            log(f"使用缓存行情 {len(df)} 条")
            return df
        except Exception as e:
            errors.append(f"缓存: {e}")

    log("行情全部失败: " + " | ".join(errors))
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


def pick_model(client: OpenAI) -> str:
    """探测可用模型，避免 400 后整场 LLM 静默失败"""
    global ACTIVE_MODEL
    if ACTIVE_MODEL:
        return ACTIVE_MODEL

    for mid in MODEL_CANDIDATES:
        try:
            log(f"探测模型: {mid}")
            resp = client.chat.completions.create(
                model=mid,
                messages=[{"role": "user", "content": "只回复：OK"}],
                max_tokens=8,
                temperature=0,
            )
            text = (resp.choices[0].message.content or "").strip()
            log(f"模型可用: {mid} → {text[:30]}")
            ACTIVE_MODEL = mid
            return mid
        except Exception as e:
            log(f"模型不可用 {mid}: {e}")
    raise RuntimeError("没有可用的 Groq 模型，请设置 GROQ_MODEL 为控制台中的有效模型名")


def call_llm(prompt: str, temperature=0.35, max_tokens=700) -> str:
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    if not GROQ_API_KEY:
        LLM_FAIL += 1
        return "【分析失败】未设置 GROQ_API_KEY"

    client = OpenAI(api_key=GROQ_API_KEY, base_url=GROQ_BASE_URL)
    try:
        model = pick_model(client)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "你是谨慎的A股短线研究助手，严格按格式输出。"},
                {"role": "user", "content": prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            raise RuntimeError("空回复")
        LLM_OK += 1
        return text
    except Exception as e:
        LLM_FAIL += 1
        if not LLM_FIRST_ERROR:
            LLM_FIRST_ERROR = str(e)
            log(f"LLM首次失败: {e}")
        return f"【分析失败】{e}"


def analyze_one(data: dict, q_score: float = 0) -> str:
    prompt = f"""现在是交易日盘前研究。请根据数据判断该股「今日」相对更可能的表现。

股票：{data['名称']}（{data['代码']}）
参考价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%
振幅：{data.get('振幅', 0)}%  量比：{data.get('量比', 0)}  换手率：{data.get('换手率', 0)}%
市盈率(动)：{data.get('市盈率-动态', 0)}  市净率：{data.get('市净率', 0)}
今开/最高/最低/昨收：{data.get('今开', 0)} / {data.get('最高', 0)} / {data.get('最低', 0)} / {data.get('昨收', 0)}
量化初筛得分：{q_score}

严格格式：
【今日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 3% / 5% / 8% / 10%
【信心】高 / 中 / 低
【核心理由】2-3句
【主要风险】2点具体风险

要求：保守；已大涨、高位放量、估值极端时不要轻易看涨。不要预测点位。
"""
    return call_llm(prompt)


def parse_fields(text: str) -> dict:
    result = {"judgment": "未知", "buyable": "观望", "position": "0%", "confidence": "低"}
    if "【分析失败】" in text:
        return result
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
            for p in ("10%", "8%", "5%", "3%", "0%"):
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


def quant_score(row) -> float:
    def f(key, default=0.0):
        try:
            v = row.get(key, default)
            return float(v) if v is not None and v == v else default
        except Exception:
            return default

    chg, vol_ratio = f("涨跌幅"), f("量比", 1.0)
    turnover, amount = f("换手率"), f("成交额")
    amplitude, price, high, low = f("振幅"), f("最新价"), f("最高"), f("最低")
    pe, pb = f("市盈率-动态", 999), f("市净率", 999)
    score = 0.0

    if 2.0 <= chg <= 5.5:
        score += 35
    elif 1.0 <= chg < 2.0 or 5.5 < chg <= 7.0:
        score += 22
    elif 0 <= chg < 1.0:
        score += 10
    elif -1.5 <= chg < 0:
        score += 8
    elif chg > 9.5:
        score -= 15
    elif chg < -3:
        score -= 20

    if vol_ratio >= 2.5:
        score += 25
    elif vol_ratio >= 1.8:
        score += 18
    elif vol_ratio >= 1.3:
        score += 10
    elif vol_ratio < 0.8:
        score -= 8

    if 3 <= turnover <= 10:
        score += 18
    elif 2 <= turnover < 3 or 10 < turnover <= 15:
        score += 10
    elif turnover > 20:
        score -= 10

    if amount >= 2e8:
        score += 12
    elif amount >= 8e7:
        score += 8
    elif amount >= MIN_AMOUNT:
        score += 4
    else:
        score -= 15

    if 3.5 <= amplitude <= 7.5:
        score += 10
    elif amplitude > 12:
        score -= 8

    if high > low and price > 0:
        pos = (price - low) / (high - low)
        if pos >= 0.7:
            score += 12
        elif pos >= 0.5:
            score += 6
        elif pos < 0.3:
            score -= 5

    if 0 < pe < 20:
        score += 3
    elif pe > 150:
        score -= 4
    if 0 < pb < 2:
        score += 2
    elif pb > 8:
        score -= 3

    return round(score, 2)


def build_quant_candidates(df, top_n=QUANT_TOP_N):
    if df is None or len(df) == 0:
        return []
    df = df.copy()
    df = df[~df["名称"].astype(str).str.contains(r"ST|退|N|\*ST", case=False, na=False)]
    df = df[df["最新价"] > 1.0]
    if "成交额" in df.columns:
        df = df[df["成交额"] >= MIN_AMOUNT]
    df["q_score"] = df.apply(quant_score, axis=1)
    df = df.sort_values("q_score", ascending=False).head(top_n)
    out = []
    for _, r in df.iterrows():
        out.append({
            "code": str(r["代码"]).zfill(6),
            "name": str(r.get("名称", "")),
            "source": "量化初筛",
            "q_score": float(r["q_score"]),
        })
    return out


def run_premarket():
    """盘前：量化初筛 → LLM精筛 → 写今日推荐池"""
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    LLM_OK = LLM_FAIL = 0
    LLM_FIRST_ERROR = ""

    ensure_dirs()
    watch = load_watch_pool()
    df = get_spot_df()
    today = now_bj().strftime("%Y-%m-%d")

    candidates = build_quant_candidates(df, top_n=QUANT_TOP_N)
    seen = {c["code"] for c in candidates}
    for item in watch:
        code = str(item.get("code", "")).zfill(6)
        if code not in seen:
            candidates.append({
                "code": code,
                "name": item.get("name", code),
                "source": "跟踪池",
                "q_score": 0.0,
            })
            seen.add(code)

    log(f"[盘前] 量化初筛候选 {len(candidates)} 只，目标 {TARGET_BULLISH}，将做 LLM 精筛")
    if not GROQ_API_KEY:
        log("警告：无 GROQ_API_KEY，将只能量化补齐")

    lines = [
        f"# 今日上涨推荐（盘前完整分析）{today}",
        "",
        f"生成时间：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
        f"初筛数量：{len(candidates)}",
        "",
        DISCLAIMER,
        "",
        "---",
        "",
    ]

    all_items, bullish_list = [], []

    for i, item in enumerate(candidates, 1):
        code, name, source = item["code"], item["name"], item["source"]
        q_score = item.get("q_score", 0.0)
        log(f"[LLM {i}/{len(candidates)}] {name} {code} q={q_score}")

        data = extract_row(df, code) if df is not None else None
        if not data:
            data = {
                "代码": code, "名称": name, "最新价": 0, "涨跌幅": 0,
                "振幅": 0, "量比": 0, "换手率": 0, "市盈率-动态": 0, "市净率": 0,
                "今开": 0, "最高": 0, "最低": 0, "昨收": 0,
            }
            analysis = (
                "【今日判断】中性\n【是否可买】观望\n【建议仓位】0%\n【信心】低\n"
                "【核心理由】无行情数据。\n【主要风险】数据缺失；无法评估"
            )
            llm_used = False
        else:
            analysis = analyze_one(data, q_score=q_score)
            llm_used = "【分析失败】" not in analysis
            time.sleep(0.4)

        fields = parse_fields(analysis)
        log(f"  → 判断={fields['judgment']} 可买={fields['buyable']} LLM={'Y' if llm_used else 'N'}")

        lines.append(
            f"""## {data['名称']}（{data['代码']}）

- 来源：{source}  量化分：{q_score}
- 参考价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%

{analysis}

---
"""
        )
        rec = {
            "code": data["代码"],
            "name": data["名称"],
            "source": source,
            "q_score": q_score,
            "price": data["最新价"],
            "change_pct": data["涨跌幅"],
            "judgment": fields["judgment"],
            "buyable": fields["buyable"],
            "position": fields["position"],
            "confidence": fields["confidence"],
            "analysis": analysis,
            "llm": llm_used,
        }
        all_items.append(rec)
        if fields["judgment"] == "看涨" and fields["buyable"] != "不建议":
            bullish_list.append(rec)

    log(f"LLM统计：成功 {LLM_OK}  失败 {LLM_FAIL}  模型={ACTIVE_MODEL}")
    if LLM_FIRST_ERROR:
        log(f"LLM首错：{LLM_FIRST_ERROR}")

    bullish_list.sort(
        key=lambda x: (
            1 if x["buyable"] == "可考虑" else 0,
            conf_score(x["confidence"]),
            x.get("q_score", 0),
            x.get("change_pct", 0),
        ),
        reverse=True,
    )
    bullish_pool = bullish_list[:TARGET_BULLISH]
    llm_selected = len(bullish_pool)

    # 仅在不足时量化补齐，并明确标注
    if len(bullish_pool) < TARGET_BULLISH and df is not None:
        need = TARGET_BULLISH - len(bullish_pool)
        log(f"LLM看涨仅 {llm_selected} 只，量化补齐 {need} 只")
        already = {x["code"] for x in bullish_pool}
        for item in candidates:
            if item["code"] in already:
                continue
            data = extract_row(df, item["code"])
            if not data:
                continue
            bullish_pool.append({
                "code": data["代码"],
                "name": data["名称"],
                "source": item.get("source", "量化") + "(量化补齐)",
                "q_score": item.get("q_score", 0),
                "price": data["最新价"],
                "change_pct": data["涨跌幅"],
                "judgment": "看涨",
                "buyable": "可考虑",
                "position": "3%",
                "confidence": "低",
                "llm": False,
                "analysis": (
                    "【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】3%\n【信心】低\n"
                    "【核心理由】量化高分补齐，未经有效LLM看涨确认。\n"
                    "【主要风险】未完整LLM精筛；短线波动；需人工复核"
                ),
            })
            if len(bullish_pool) >= TARGET_BULLISH:
                break

    (PRED_DIR / f"{today}-full.md").write_text("\n".join(lines), encoding="utf-8")
    (PRED_DIR / f"{today}-full.json").write_text(
        json.dumps({"date": today, "items": all_items, "llm_ok": LLM_OK, "llm_fail": LLM_FAIL},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    blines = [
        f"# 今日上涨推荐股 {today}",
        "",
        f"共 {len(bullish_pool)} 只（目标 {TARGET_BULLISH}）",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间 · 盘前",
        f"LLM精筛成功：{LLM_OK}  失败：{LLM_FAIL}  模型：{ACTIVE_MODEL or '无'}",
        f"LLM选出看涨：{llm_selected}  量化补齐：{len(bullish_pool) - llm_selected}",
        "",
        DISCLAIMER,
        "",
        "| 序号 | 代码 | 名称 | 来源 | 参考价 | 仓位 | 信心 | 可买 | 量化分 | LLM |",
        "|------|------|------|------|--------|------|------|------|--------|-----|",
    ]
    for idx, b in enumerate(bullish_pool, 1):
        blines.append(
            f"| {idx} | {b['code']} | {b['name']} | {b['source']} | {b['price']} | "
            f"{b['position']} | {b['confidence']} | {b['buyable']} | {b.get('q_score', 0)} | "
            f"{'Y' if b.get('llm') else 'N'} |"
        )
    blines.append("")
    for b in bullish_pool:
        blines.append(
            f"## {b['name']}（{b['code']}）\n\n"
            f"来源：{b['source']}  量化分：{b.get('q_score', 0)}\n\n{b['analysis']}\n\n---\n"
        )

    content_md = "\n".join(blines)
    meta = {
        "date": today,
        "mode": "premarket",
        "count": len(bullish_pool),
        "llm_ok": LLM_OK,
        "llm_fail": LLM_FAIL,
        "model": ACTIVE_MODEL,
        "items": bullish_pool,
    }
    for prefix in (f"{today}-today", f"{today}-bullish"):
        (PRED_DIR / f"{prefix}.md").write_text(content_md, encoding="utf-8")
        (PRED_DIR / f"{prefix}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    log(f"[盘前] 写入今日推荐 {len(bullish_pool)} 只 → {today}-today.md")
    if LLM_OK == 0 and len(candidates) > 0:
        log("严重警告：LLM全部失败，本池主要是量化补齐，请检查 GROQ_MODEL")
    return today


def analyze_failure(name, code, change_pct, old_price, new_price) -> str:
    return call_llm(
        f"""今日推荐失败复盘。
股票：{name}（{code}）盘前推荐看涨，参考价{old_price}，今日涨跌幅{change_pct}%，现价{new_price}。
输出：
【失败类型】假突破 / 情绪退潮 / 估值压力 / 大盘拖累 / 其他
【可能原因】2句
【以后注意】1句
""",
        temperature=0.4,
        max_tokens=350,
    )


def run_review():
    """当日复盘：验证今天盘前推荐池"""
    ensure_dirs()
    today = now_bj().strftime("%Y-%m-%d")
    path = PRED_DIR / f"{today}-today.json"
    if not path.exists():
        path = PRED_DIR / f"{today}-bullish.json"
    if not path.exists():
        log(f"无今日盘前推荐池，跳过复盘")
        return

    items = json.loads(path.read_text(encoding="utf-8")).get("items", [])
    if not items:
        log("今日推荐池为空")
        return

    log(f"[复盘] 验证今日推荐 {today} 共 {len(items)} 只")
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
                time.sleep(0.4)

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
            "# 今日推荐池胜率（盘前→当日复盘）\n\n"
            "| 日期 | 正确 | 有效样本 | 胜率 |\n|------|------|----------|------|\n" + line + "\n",
            encoding="utf-8",
        )
    else:
        with open(WINRATE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    log(f"[复盘] 胜率 {winrate:.1f}%")


def main():
    log("=" * 50)
    log("盘前预测今日 + 量化初筛 + LLM精筛")
    log("=" * 50)
    ensure_dirs()

    mode = os.getenv("JOB_MODE", "").strip().lower()
    if mode not in ("premarket", "review"):
        mode = "review" if now_bj().hour >= 15 else "premarket"
    log(f"模式={mode} 北京时间={now_bj().strftime('%Y-%m-%d %H:%M:%S')}")

    if mode == "review":
        run_review()
    else:
        run_premarket()

    log("完成")
    log(DISCLAIMER)


if __name__ == "__main__":
    main()
