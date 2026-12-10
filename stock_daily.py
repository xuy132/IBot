def _em_pool_get(endpoint: str, date_str_compact: str) -> list:
    url = (
        f"https://push2ex.eastmoney.com/getTopic{endpoint}"
        f"?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt"
        f"&Pageindex=0&pagesize=500&sort=fbt:asc&date={date_str_compact}"
    )
    try:
        r = requests.get(url, timeout=8, headers={"Referer": "https://quote.eastmoney.com/"})
        data = r.json().get("data") or {}
        return data.get("pool") or []
    except Exception as e:
        log(f"东财 {endpoint} 拉取异常: {e}")
        return []


def _is_non_st(item: dict) -> bool:
    name = str(item.get("n") or item.get("name") or "").upper()
    return ("ST" not in name) and ("退" not in name)


def build_micro_sentiment_snapshot(trade_date_str: str, breadth_stats: dict, indices_map: dict) -> dict:
    """
    生成 A 股微观盘面与情绪分布快照，并滚动维护最近交易日温度标签（供前端展示 前5日 + 今日实时 共6天）
    """
    compact_dt = trade_date_str.replace("-", "")
    zt_raw = [x for x in _em_pool_get("ZTPool", compact_dt) if _is_non_st(x)]
    dt_raw = [x for x in _em_pool_get("DTPool", compact_dt) if _is_non_st(x)]
    zb_raw = [x for x in _em_pool_get("ZBPool", compact_dt) if _is_non_st(x)]
    zr_raw = [x for x in _em_pool_get("ZRZTPool", compact_dt) if _is_non_st(x)]

    lu_cnt = len(zt_raw) if zt_raw else int(breadth_stats.get("limit_up", 0))
    ld_cnt = len(dt_raw) if dt_raw else int(breadth_stats.get("limit_down", 0))
    zb_cnt = len(zb_raw)

    one_word_up = sum(
        1 for x in zt_raw
        if int(x.get("zbc") or 0) == 0 and float(x.get("l") or 0) >= float(x.get("p") or 0) > 0
    )
    one_word_dn = sum(
        1 for x in dt_raw
        if int(x.get("oc") or 0) == 0 and float(x.get("h") or 0) <= float(x.get("p") or 0) > 0
    )

    seal_rate = round(lu_cnt / max(1, lu_cnt + zb_cnt) * 100.0, 1) if (lu_cnt + zb_cnt) > 0 else 0.0

    # 连板梯队（2板 ~ 最高板）
    ladder_counter = {}
    max_board = 1 if lu_cnt > 0 else 0
    for x in zt_raw:
        lb = int(x.get("lbc") or 1)
        if lb > max_board:
            max_board = lb
        if lb >= 2:
            ladder_counter[lb] = ladder_counter.get(lb, 0) + 1
    ladder_list = [{"board": b, "count": ladder_counter[b]} for b in sorted(ladder_counter.keys(), reverse=True)]

    # 昨涨停今日表现与连板晋级率
    zr_cnt = len(zr_raw)
    if zr_cnt > 0:
        zr_chgs = [float(x.get("zdp") or 0) for x in zr_raw]
        zr_avg_pct = round(sum(zr_chgs) / zr_cnt, 2)
        zr_red_rate = round(sum(1 for v in zr_chgs if v > 0) / zr_cnt * 100.0, 1)
        zr_open_pcts = []
        for x in zr_raw:
            yc = float(x.get("yc") or 0)
            op = float(x.get("o") or 0)
            if yc > 0 and op > 0:
                zr_open_pcts.append((op - yc) / yc * 100.0)
        zr_open_avg = round(sum(zr_open_pcts) / len(zr_open_pcts), 2) if zr_open_pcts else 0.0
        promoted_cnt = sum(1 for x in zr_raw if int(x.get("lbc") or 0) >= 2)
        promote_rate = round(promoted_cnt / zr_cnt * 100.0, 1)
    else:
        zr_avg_pct, zr_red_rate, zr_open_avg, promoted_cnt, promote_rate = 0.0, 0.0, 0.0, 0, 0.0

    # 两市成交额（亿元）
    sh_amt = float((indices_map.get("sh000001") or {}).get("amount_yi") or 0)
    sz_amt = float((indices_map.get("sz399001") or {}).get("amount_yi") or 0)
    total_amount_yi = round(sh_amt + sz_amt)

    # 情绪标签判定（启动 / 主升 / 分歧 / 冰点）
    up_ratio = float(breadth_stats.get("up_ratio_pct", 50.0))
    if lu_cnt < 45 and (ld_cnt >= 25 or up_ratio < 25.0 or seal_rate < 62.0):
        regime_tag = "冰点"
    elif lu_cnt >= 85 and ld_cnt <= 10 and seal_rate >= 72.0:
        regime_tag = "主升"
    elif lu_cnt >= 65 and ld_cnt <= 8 and up_ratio >= 55.0:
        regime_tag = "启动"
    else:
        regime_tag = "分歧"

    # 滚动更新历史情绪温度文件（保留最近12个交易日，前端自动取前5日 + 今日实时 = 6天）
    hist_path = os.path.join("stock", "sentiment_history.json")
    hist_list = load_json_safe(hist_path, [])
    if not isinstance(hist_list, list):
        hist_list = []
    hist_map = {str(h.get("date")): h for h in hist_list if h.get("date")}
    hist_map[trade_date_str] = {
        "date": trade_date_str,
        "mmdd": trade_date_str[5:],
        "tag": regime_tag,
        "lu": lu_cnt,
        "ld": ld_cnt,
    }
    recent_records = [hist_map[k] for k in sorted(hist_map.keys())[-12:]]
    save_json_safe(hist_path, recent_records)

    return {
        "date": trade_date_str,
        "regime_tag": regime_tag,
        "non_st_lu": lu_cnt,
        "non_st_ld": ld_cnt,
        "one_word_up": one_word_up,
        "one_word_dn": one_word_dn,
        "seal_rate_pct": seal_rate,
        "total_amount_yi": total_amount_yi,
        "zb_count": zb_cnt,
        "max_board": max_board,
        "zr_sample": zr_cnt,
        "zr_avg_pct": zr_avg_pct,
        "zr_red_rate": zr_red_rate,
        "zr_open_avg_pct": zr_open_avg,
        "promoted_cnt": promoted_cnt,
        "promote_rate": promote_rate,
        "ladder": ladder_list,
        "recent_days": recent_records[-6:],
    }
