#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘前预测今日 + 当日复盘
目录：latest 固定入口 + archive 按 年/月/日 归档（同时输出 JSON 供 Cloudflare Pages 看板渲染）
"""

import os
import json
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import akshare as ak
from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = BASE_DIR / "stock"
POOL_FILE = STOCK_DIR / "pool.json"

PRED_LATEST = STOCK_DIR / "predictions" / "latest"
PRED_ARCHIVE = STOCK_DIR / "predictions" / "archive"

VERI_LATEST = STOCK_DIR / "verifications" / "latest.md"
VERI_LATEST_JSON = STOCK_DIR / "verifications" / "latest.json"
VERI_ARCHIVE = STOCK_DIR / "verifications" / "archive"

LEARN_LATEST = STOCK_DIR / "learning" / "latest.md"
LEARN_ARCHIVE = STOCK_DIR / "learning" / "archive"

STATS_DIR = STOCK_DIR / "stats"
WINRATE_FILE = STATS_DIR / "winrate.md"
SPOT_CACHE = STOCK_DIR / "spot_cache.parquet"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
MODEL_CANDIDATES = [
    m.strip()
    for m in os.getenv(
        "GROQ_MODEL",
        "llama-3.1-8b-instant,llama-3.3-70b-versatile,openai/gpt-oss-20b",
    ).split(",")
    if m.strip()
]

TARGET_BULLISH = 50
QUANT_TOP_N = 80
MIN_AMOUNT = 3e7
BJ = ZoneInfo("Asia/Shanghai")

DISCLAIMER = """
【重要免责声明】
本系统仅供学习与研究使用，不构成任何投资建议。
「今日上涨推荐池」仅为公开数据与模型给出的候选，不保证当日上涨。
股市有风险，投资需谨慎。请独立判断并自行承担一切后果。
"""

ACTIVE_MODEL = None
LLM_OK = 0
LLM_FAIL = 0
LLM_FIRST_ERROR = ""


def log(msg: str):
    print(msg, flush=True)


def now_bj() -> datetime:
    return datetime.now(BJ)


def ensure_dirs():
    for d in [PRED_LATEST, PRED_ARCHIVE, VERI_ARCHIVE, LEARN_ARCHIVE, STATS_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def day_parts(dt: datetime | None = None):
    dt = dt or now_bj()
    return dt.strftime("%Y"), dt.strftime("%m"), dt.strftime("%d"), dt.strftime("%Y-%m-%d")


def archive_dir(root: Path, dt: datetime | None = None) -> Path:
    y, m, d, _ = day_parts(dt)
    p = root / y / m / d
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_text(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def save_prediction_bundle(today: str, today_md: str, today_meta: dict, full_md: str, full_meta: dict):
    """同时写入 latest + archive/年/月/日"""
    y, m, d = today.split("-")[0], today.split("-")[1], today.split("-")[2]
    arch = PRED_ARCHIVE / y / m / d
    arch.mkdir(parents=True, exist_ok=True)

    write_text(PRED_LATEST / "today.md", today_md)
    write_json(PRED_LATEST / "today.json", today_meta)
    write_text(PRED_LATEST / "full.md", full_md)
    write_json(PRED_LATEST / "full.json", full_meta)

    write_text(arch / "today.md", today_md)
    write_json(arch / "today.json", today_meta)
    write_text(arch / "full.md", full_md)
    write_json(arch / "full.json", full_meta)

    # 兼容旧网页路径
    old = STOCK_DIR / "predictions"
    write_text(old / f"{today}-today.md", today_md)
    write_json(old / f"{today}-today.json", today_meta)
    write_text(old / f"{today}-bullish.md", today_md)
    write_json(old / f"{today}-bullish.json", today_meta)


def load_watch_pool():
    if not POOL_FILE.exists():
        return []
    with open(POOL_FILE, "r", encoding="utf-8") as f:
        return json.load(f).get("stocks", [])


def _normalize_df(df):
    col_map = {
        "code": "代码",
        "name": "名称",
        "trade": "最新价",
        "price": "最新价",
        "changepercent": "涨跌幅",
        "change": "涨跌幅",
        "volume": "成交量",
        "amount": "成交额",
        "high": "最高",
        "low": "最低",
        "open": "今开",
        "settlement": "昨收",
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
                time.sleep(20 if ("限流" in err or "断开" in err) else 3 + attempt * 2)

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
    raise RuntimeError("没有可用 Groq 模型，请设置 GROQ_MODEL")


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
    prompt = f"""盘前研究：判断该股「今日」相对更可能的表现。
股票：{data['名称']}（{data['代码']}）
参考价：{data['最新价']}  涨跌幅：{data['涨跌幅']}%
振幅：{data.get('振幅', 0)}%  量比：{data.get('量比', 0)}  换手率：{data.get('换手率', 0)}%
市盈率(动)：{data.get('市盈率-动态', 0)}  市净率：{data.get('市净率', 0)}
今开/最高/最低/昨收：{data.get('今开', 0)} / {data.get('最高', 0)} / {data.get('最低', 0)} / {data.get('昨收', 0)}
量化得分：{q_score}

严格格式：
【今日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 3% / 5% / 8% / 10%
【信心】高 / 中 / 低
【核心理由】2-3句
【主要风险】2点
要求保守，不要预测点位。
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
    return [
        {
            "code": str(r["代码"]).zfill(6),
            "name": str(r.get("名称", "")),
            "source": "量化初筛",
            "q_score": float(r["q_score"]),
        }
        for _, r in df.iterrows()
    ]


def run_premarket():
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    LLM_OK = LLM_FAIL = 0
    LLM_FIRST_ERROR = ""
    ensure_dirs()

    watch = load_watch_pool()
    df = get_spot_df()
    today = now_bj().strftime("%Y-%m-%d")

    candidates = build_quant_candidates(df, QUANT_TOP_N)
    seen = {c["code"] for c in candidates}
    for item in watch:
        code = str(item.get("code", "")).zfill(6)
        if code not in seen:
            candidates.append(
                {
                    "code": code,
                    "name": item.get("name", code),
                    "source": "跟踪池",
                    "q_score": 0.0,
                }
            )
            seen.add(code)

    log(f"[盘前] 初筛 {len(candidates)} 只，目标 {TARGET_BULLISH}")

    full_lines = [
        f"# 今日完整分析 {today}",
        "",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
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
                "代码": code,
                "名称": name,
                "最新价": 0,
                "涨跌幅": 0,
                "振幅": 0,
                "量比": 0,
                "换手率": 0,
                "市盈率-动态": 0,
                "市净率": 0,
                "今开": 0,
                "最高": 0,
                "最低": 0,
                "昨收": 0,
            }
            analysis = (
                "【今日判断】中性\n【是否可买】观望\n【建议仓位】0%\n【信心】低\n"
                "【核心理由】无行情。\n【主要风险】数据缺失；无法评估"
            )
            llm_used = False
        else:
            analysis = analyze_one(data, q_score)
            llm_used = "【分析失败】" not in analysis
            time.sleep(0.35)

        fields = parse_fields(analysis)
        log(f"  → {fields['judgment']}/{fields['buyable']} LLM={'Y' if llm_used else 'N'}")
        full_lines.append(
            f"## {data['名称']}（{data['代码']}）\n\n"
            f"- 来源：{source} 量化分：{q_score}\n- 参考价：{data['最新价']} 涨跌幅：{data['涨跌幅']}%\n\n"
            f"{analysis}\n\n---\n"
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

    log(f"LLM 成功={LLM_OK} 失败={LLM_FAIL} 模型={ACTIVE_MODEL}")
    if LLM_FIRST_ERROR:
        log(f"LLM首错: {LLM_FIRST_ERROR}")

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

    if len(bullish_pool) < TARGET_BULLISH and df is not None:
        log(f"LLM看涨仅 {llm_selected}，量化补齐中…")
        already = {x["code"] for x in bullish_pool}
        for item in candidates:
            if item["code"] in already:
                continue
            data = extract_row(df, item["code"])
            if not data:
                continue
            bullish_pool.append(
                {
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
                        "【核心理由】量化补齐，未经有效LLM确认。\n【主要风险】未完整精筛；短线波动；需人工复核"
                    ),
                }
            )
            if len(bullish_pool) >= TARGET_BULLISH:
                break

    today_lines = [
        f"# 今日上涨推荐股 {today}",
        "",
        f"共 {len(bullish_pool)} 只（目标 {TARGET_BULLISH}）",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间 · 盘前",
        f"LLM成功：{LLM_OK} 失败：{LLM_FAIL} 模型：{ACTIVE_MODEL or '无'}",
        f"LLM选出：{llm_selected}  量化补齐：{len(bullish_pool) - llm_selected}",
        "",
        DISCLAIMER,
        "",
        "| 序号 | 代码 | 名称 | 来源 | 参考价 | 仓位 | 信心 | 可买 | 量化分 | LLM |",
        "|------|------|------|------|--------|------|------|------|--------|-----|",
    ]
    for idx, b in enumerate(bullish_pool, 1):
        today_lines.append(
            f"| {idx} | {b['code']} | {b['name']} | {b['source']} | {b['price']} | "
            f"{b['position']} | {b['confidence']} | {b['buyable']} | {b.get('q_score', 0)} | "
            f"{'Y' if b.get('llm') else 'N'} |"
        )
    today_lines.append("")
    for b in bullish_pool:
        today_lines.append(f"## {b['name']}（{b['code']}）\n\n来源：{b['source']}\n\n{b['analysis']}\n\n---\n")

    updated_str = now_bj().strftime("%Y-%m-%d %H:%M:%S")
    today_meta = {
        "date": today,
        "updated_at": updated_str,
        "mode": "premarket",
        "count": len(bullish_pool),
        "llm_ok": LLM_OK,
        "llm_fail": LLM_FAIL,
        "model": ACTIVE_MODEL,
        "items": bullish_pool,
    }
    full_meta = {
        "date": today,
        "updated_at": updated_str,
        "items": all_items,
        "llm_ok": LLM_OK,
        "llm_fail": LLM_FAIL,
    }
    save_prediction_bundle(today, "\n".join(today_lines), today_meta, "\n".join(full_lines), full_meta)
    log(f"[盘前] latest + archive/{today.replace('-', '/')} 已写入")
    if LLM_OK == 0 and candidates:
        log("严重警告：LLM 全失败，结果以量化补齐为主")


def run_review():
    ensure_dirs()
    today = now_bj().strftime("%Y-%m-%d")
    path = PRED_LATEST / "today.json"
    if not path.exists():
        legacy = STOCK_DIR / "predictions" / f"{today}-today.json"
        path = legacy if legacy.exists() else STOCK_DIR / "predictions" / f"{today}-bullish.json"
    if not path.exists():
        log("无今日推荐池，跳过复盘")
        return

    pred_meta = json.loads(path.read_text(encoding="utf-8"))
    pred_date = pred_meta.get("date", today)
    items = pred_meta.get("items", [])
    if not items:
        log("推荐池为空")
        return

    log(f"[复盘] {today}（对应推荐池 {pred_date}）共 {len(items)} 只")
    df = get_spot_df()
    correct = total_valid = 0
    details, fails, review_items = [], [], []

    for item in items:
        code, name = item["code"], item["name"]
        old_price = item.get("price", 0)
        data = extract_row(df, code)
        if not data:
            details.append(f"- {name}（{code}）：无收盘数据")
            review_items.append(
                {
                    "code": code,
                    "name": name,
                    "ref_price": old_price,
                    "close_price": None,
                    "change_pct": None,
                    "actual": "无数据",
                    "hit": False,
                }
            )
            continue

        change = data["涨跌幅"]
        actual = "上涨" if change > 0 else ("下跌" if change < 0 else "平盘")
        hit = change > 0
        total_valid += 1
        if hit:
            correct += 1
            details.append(f"- ✓ {name}（{code}）：看涨 → {actual} {change}%")
        else:
            details.append(f"- ✗ {name}（{code}）：看涨 → {actual} {change}%")
            if GROQ_API_KEY:
                fails.append(
                    f"## {name}（{code}）\n\n实际：{actual} {change}%\n\n"
                    + call_llm(
                        f"失败复盘：{name}({code}) 盘前看涨 参考价{old_price} 今日{change}% 现价{data['最新价']}。"
                        "输出：【失败类型】…\n【可能原因】2句\n【以后注意】1句",
                        temperature=0.4,
                        max_tokens=300,
                    )
                    + "\n\n---\n"
                )
                time.sleep(0.35)

        review_items.append(
            {
                "code": code,
                "name": name,
                "ref_price": old_price,
                "close_price": data["最新价"],
                "change_pct": change,
                "actual": actual,
                "hit": hit,
            }
        )

    winrate = (correct / total_valid * 100) if total_valid else 0.0
    updated_str = now_bj().strftime("%Y-%m-%d %H:%M:%S")
    report = [
        f"# 今日推荐复盘 {today}",
        "",
        f"时间：{updated_str} 北京时间",
        f"推荐池日期：{pred_date}",
        f"样本：{total_valid} 正确：{correct} 胜率：{winrate:.1f}%",
        "",
        DISCLAIMER,
        "",
        "## 明细",
        "",
    ] + details

    text = "\n".join(report)
    write_text(VERI_LATEST, text)
    write_text(archive_dir(VERI_ARCHIVE) / "review.md", text)

    # 输出结构化复盘 JSON 供 Cloudflare Pages 网页直接渲染
    review_meta = {
        "date": today,
        "pred_date": pred_date,
        "updated_at": updated_str,
        "total": total_valid,
        "correct": correct,
        "winrate": round(winrate, 1),
        "items": review_items,
    }
    write_json(VERI_LATEST_JSON, review_meta)
    write_json(archive_dir(VERI_ARCHIVE) / "review.json", review_meta)

    # 即使零失败也写入当日归档，避免 archive 目录缺失或为空
    if fails:
        learn = f"# 失败学习 {today}\n\n{DISCLAIMER}\n\n" + "\n".join(fails)
    else:
        reason = "今日有效样本全部上涨，无失败案例" if total_valid > 0 else "今日无有效收盘样本或未启用 LLM 复盘"
        learn = (
            f"# 复盘学习 {today}\n\n"
            f"时间：{updated_str} 北京时间\n\n"
            f"说明：{reason}（有效样本 {total_valid}，正确 {correct}，胜率 {winrate:.1f}%）。\n"
        )
    write_text(LEARN_LATEST, learn)
    write_text(archive_dir(LEARN_ARCHIVE) / "learning.md", learn)

    line = f"| {today} | {correct} | {total_valid} | {winrate:.1f}% |"
    if not WINRATE_FILE.exists():
        write_text(
            WINRATE_FILE,
            "# 胜率（盘前→当日复盘）\n\n| 日期 | 正确 | 有效样本 | 胜率 |\n|------|------|----------|------|\n" + line + "\n",
        )
    else:
        with open(WINRATE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    log(f"[复盘] 胜率 {winrate:.1f}% → verifications/latest.md + latest.json")


def main():
    log("=" * 50)
    log("目录：latest 固定入口 + archive/年/月/日")
    log("=" * 50)
    ensure_dirs()

    mode = os.getenv("JOB_MODE", "").strip().lower()
    if mode not in ("premarket", "review"):
        mode = "review" if now_bj().hour >= 15 else "premarket"

    log(f"模式={mode} 时间={now_bj().strftime('%Y-%m-%d %H:%M:%S')}")
    if mode == "review":
        run_review()
    else:
        run_premarket()
    log("完成")


if __name__ == "__main__":
    main()
