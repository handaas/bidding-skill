#!/usr/bin/env python3
"""Dual-perspective Tender Profile (招标画像) & Bid-Win Profile (中标画像) engine + rich visual renderer.

Synthesizes structured, decision-ready portraits from full-population upstream statistics
and deduplicated project-level records without fabricating missing values or altering
upstream percentage precision, and renders intuitive visual dual-portrait HTML/SVG/Markdown.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import statistics
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from bidding_hygiene import (
    normalize_date_str,
    normalize_entity_key,
    parse_clean_amount_wan,
)
from chart_evidence import describe_svg

from bidding_visuals import (
    highlight_conclusion_html,
    highlight_conclusion_markdown,
)

_TENDER_ROLE_HINTS = ("招标", "采购", "业主", "发包", "甲方")
_WIN_ROLE_HINTS = ("中标", "候选", "成交", "乙方", "供应")
_GOV_ORG_RE = re.compile(r"(政府|管理局|委员会|公安局|财政局|卫健|医院|学院|大学|中学|小学|研究院|中心|局$|厅$|院$)")
_SOE_ORG_RE = re.compile(r"(中国|中铁|中建|中交|中冶|中核|中广核|国家电网|南方电网|石油|石化|移动|联通|电信|铁塔|航天|航空|兵器|电建|能建|建工|城投|国投|交通投资|铁路)")


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split()) or default


def _esc(v: Any) -> str:
    return html.escape(str(v if v is not None else "-"), quote=True)


def _to_float(v: Any) -> Optional[float]:
    if v in (None, "", "-", "—") or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _fmt_upstream_pct(raw: Any) -> str:
    """Preserve upstream percentage precision verbatim without fixed-decimal rounding."""
    if raw in (None, "", "-", "—") or isinstance(raw, bool):
        return ""
    s = str(raw).strip()
    if not s or s == "-":
        return ""
    if s.endswith("%"):
        return s
    try:
        float(s.replace(",", ""))
        return f"{s}%"
    except (TypeError, ValueError):
        return s


def _fmt_int_display(val: Any) -> str:
    num = _to_float(val)
    if num is None:
        return _s(val)
    if float(num).is_integer():
        return f"{int(num):,}"
    return f"{num:,.2f}"


def _extract_org_names(val: Any) -> List[str]:
    out: List[str] = []
    if isinstance(val, list):
        for el in val:
            if isinstance(el, Mapping):
                n = _s(el.get("name") or el.get("enterpriseName"), "")
                if n and n != "-":
                    out.append(n)
            elif isinstance(el, str) and el.strip() and el.strip() != "-":
                out.append(el.strip())
    elif isinstance(val, str) and val.strip() and val.strip() != "-":
        out.append(val.strip())
    return list(dict.fromkeys(out))


def _amount_tier_sort_key(label: str) -> Tuple[int, float, str]:
    """Order amount intervals from smallest to largest for clean stacked bar presentation."""
    s = str(label or "")
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]
    if "以下" in s or "小于" in s:
        return (0, nums[0] if nums else 0.0, s)
    if "以上" in s or "及以上" in s or "大于" in s:
        return (2, nums[0] if nums else 999999.0, s)
    if nums:
        return (1, nums[0], s)
    return (3, 0.0, s)


def _extract_top_bars(
    rows: Sequence[Mapping[str, Any]],
    *,
    limit: int = 5,
    order_by_tier: bool = False,
) -> List[Dict[str, Any]]:
    """Build sorted proportional bar items while preserving exact upstream percentage strings."""
    parsed: List[Dict[str, Any]] = []
    for r in rows or []:
        if not isinstance(r, Mapping):
            continue
        name = _s(r.get("名称"), "")
        cnt = _to_float(r.get("数量"))
        pct_num = _to_float(r.get("占比"))
        pct_disp = _fmt_upstream_pct(r.get("占比"))
        if not name or cnt is None:
            continue
        parsed.append({
            "name": name,
            "count": int(cnt) if float(cnt).is_integer() else round(cnt, 2),
            "count_display": _fmt_int_display(cnt),
            "pct_num": pct_num,
            "share_display": pct_disp,
        })
    if not parsed:
        return []

    if order_by_tier:
        parsed.sort(key=lambda x: _amount_tier_sort_key(x["name"]))
        selected = parsed[:limit]
    else:
        parsed.sort(key=lambda x: (-float(x["count"]), x["name"]))
        selected = parsed[:limit]

    max_cnt = max(float(x["count"]) for x in selected) or 1.0
    sum_all_cnt = sum(float(x["count"]) for x in parsed) or 1.0
    sum_sel_pct = sum(float(x["pct_num"]) for x in selected if x["pct_num"] is not None)
    all_have_pct = all(x["pct_num"] is not None for x in selected)

    for item in selected:
        item["bar_pct"] = max(8.0, round(float(item["count"]) / max_cnt * 100.0, 1))
        if all_have_pct and sum_sel_pct > 0:
            item["seg_pct"] = round(float(item["pct_num"]) / sum_sel_pct * 100.0, 1)
        else:
            item["seg_pct"] = round(float(item["count"]) / sum_all_cnt * 100.0, 1)
        if not item["share_display"]:
            # Derived share within returned items (explicitly marked as approx)
            item["share_display"] = f"约 {float(item['count']) / sum_all_cnt * 100.0:.1f}%"
            item["share_is_derived"] = True
        else:
            item["share_is_derived"] = False
    return selected


def _conc_summary(rows: Sequence[Mapping[str, Any]], top_n: int = 3) -> Dict[str, Any]:
    if not rows:
        return {}
    items: List[Tuple[str, float, Optional[float], str]] = []
    for r in rows:
        if not isinstance(r, Mapping):
            continue
        name = _s(r.get("名称"), "")
        cnt = _to_float(r.get("数量"))
        pct = _to_float(r.get("占比"))
        pct_disp = _fmt_upstream_pct(r.get("占比"))
        if name and cnt is not None:
            items.append((name, cnt, pct, pct_disp))
    if not items:
        return {}
    items.sort(key=lambda x: -x[1])
    total_cnt = sum(x[1] for x in items)
    top_names = [x[0] for x in items[:top_n]]
    if all(x[2] is not None for x in items):
        top1_pct = items[0][2] or 0.0
        top1_disp = items[0][3] or f"{top1_pct:.1f}%"
        cr = sum(x[2] or 0.0 for x in items[:top_n])
        basis = "upstream_share"
    else:
        top1_pct = (items[0][1] / total_cnt * 100.0) if total_cnt > 0 else 0.0
        top1_disp = f"约 {top1_pct:.1f}%"
        cr = (sum(x[1] for x in items[:top_n]) / total_cnt * 100.0) if total_cnt > 0 else 0.0
        basis = "returned_rows"
    return {
        "top_name": items[0][0],
        "top_count": int(items[0][1]) if float(items[0][1]).is_integer() else round(items[0][1], 2),
        "top_share_pct": round(top1_pct, 1),
        "top_share_display": top1_disp,
        "cr_pct": round(cr, 1),
        "top_names": top_names,
        "item_count": len(items),
        "total_count": int(total_cnt) if float(total_cnt).is_integer() else round(total_cnt, 2),
        "basis": basis,
    }


def _trend_summary(rows: Sequence[Mapping[str, Any]], *, as_of_year: int) -> Dict[str, Any]:
    series: List[Tuple[int, int]] = []
    for r in rows or []:
        if not isinstance(r, Mapping):
            continue
        y_raw = str(r.get("年份") or "").strip()
        v = _to_float(r.get("数量"))
        if len(y_raw) >= 4 and y_raw[:4].isdigit() and v is not None:
            series.append((int(y_raw[:4]), int(round(v))))
    if not series:
        return {}
    series.sort(key=lambda x: x[0])
    total_sum = sum(v for _, v in series)
    peak_val = max(v for _, v in series)
    peak_years = [str(y) for y, v in series if v == peak_val]
    latest_y, latest_v = series[-1]
    partial_year = latest_y if latest_y == as_of_year else None
    complete = [(y, v) for y, v in series if y != partial_year]
    yoy_text = "可用完整年度不足，未计算同比"
    yoy_badge = "样本期平稳"
    yoy_tone = "flat"
    momentum = "平稳"
    if len(complete) >= 2:
        (py, pv), (cy, cv) = complete[-2], complete[-1]
        if pv > 0:
            pct = (cv - pv) / pv * 100.0
            if pct >= 15:
                momentum = "明显扩张"
                yoy_tone = "up"
            elif pct >= 5:
                momentum = "温和增长"
                yoy_tone = "up"
            elif pct <= -15:
                momentum = "阶段回落"
                yoy_tone = "down"
            elif pct <= -5:
                momentum = "小幅回调"
                yoy_tone = "down"
            yoy_badge = f"{cy}同比 {'+' if pct >= 0 else ''}{pct:.1f}%"
            yoy_text = f"{cy} 年较 {py} 年{'增长' if pct >= 0 else '下降'} {abs(pct):.1f}%（{cv:,} vs {pv:,}）"
        else:
            yoy_badge = f"{cy}年 {cv:,} 项"
            yoy_text = f"{cy} 年记录 {cv:,} 条（{py} 年为 0）"

    # Build display bar list (latest 8 years so SVG labels remain crisp)
    display_slice = series[-8:]
    slice_max = max(v for _, v in display_slice) or 1
    bars = [
        {
            "year": str(y),
            "count": v,
            "is_peak": v == peak_val,
            "is_partial": (partial_year is not None and y == partial_year),
            "height_pct": max(8.0, round(v / slice_max * 100.0, 1)),
        }
        for y, v in display_slice
    ]

    return {
        "years_span": f"{series[0][0]}–{series[-1][0]}（共 {len(series)} 个年度）",
        "total_years": len(series),
        "total_records": total_sum,
        "peak_years": "、".join(peak_years),
        "peak_value": peak_val,
        "latest_year": latest_y,
        "latest_value": latest_v,
        "partial_year": partial_year,
        "yoy_text": yoy_text,
        "yoy_badge": yoy_badge,
        "yoy_tone": yoy_tone,
        "momentum": momentum,
        "bars": bars,
    }


def _classify_item_side(item: Mapping[str, Any], subj_key: str) -> str:
    """Classify a bidding detail record as 'tender' (subject is buyer), 'win' (subject is winner), or 'other'."""
    buyers = [normalize_entity_key(x) for x in _extract_org_names(item.get("biddingPurchasingInfoList") or item.get("purchasingBidderList"))]
    winners = [normalize_entity_key(x) for x in _extract_org_names(item.get("biddingWinningInfoList"))]
    if subj_key:
        if any(subj_key == b or (len(subj_key) >= 6 and subj_key in b) for b in buyers):
            return "tender"
        if any(subj_key == w or (len(subj_key) >= 6 and subj_key in w) for w in winners):
            return "win"
    role = str(item.get("role") or "")
    info_type = str(item.get("infoType") or item.get("biddingInfoType") or "")
    if any(k in role for k in _WIN_ROLE_HINTS):
        return "win"
    if any(k in role for k in _TENDER_ROLE_HINTS):
        return "tender"
    if any(k in info_type for k in ("中标", "候选", "成交")):
        return "win"
    if any(k in info_type for k in ("招标", "采购")):
        return "tender"
    return "other"


def _classify_org_segment(name: str) -> str:
    if _SOE_ORG_RE.search(name):
        return "央国企/大型公用集团"
    if _GOV_ORG_RE.search(name):
        return "政府/医院/高校及事业单位"
    return "产业/民营及市场化企业"


def _quarter_stats(dates: Sequence[str]) -> Tuple[str, List[Dict[str, Any]]]:
    q_counts: Dict[str, int] = {"Q1": 0, "Q2": 0, "Q3": 0, "Q4": 0}
    for d in dates:
        if len(d) >= 7 and d[5:7].isdigit():
            m = int(d[5:7])
            if 1 <= m <= 12:
                q = f"Q{(m - 1) // 3 + 1}"
                q_counts[q] += 1
    tot = sum(q_counts.values())
    if tot == 0:
        return "样本日期不足，暂未形成明显季节节奏", []
    ranked = sorted(((q, n) for q, n in q_counts.items() if n > 0), key=lambda x: (-x[1], x[0]))
    top_q, top_n = ranked[0]
    if tot >= 4 and top_n / tot >= 0.45:
        rhythm_text = f"样本发布相对集中于 {top_q}（{top_n}/{tot} 条，约 {top_n / tot * 100:.0f}%）"
    else:
        rhythm_text = "、".join(f"{q}({n}条)" for q, n in ranked)
    max_q = max(q_counts.values()) or 1
    dist = [
        {
            "q": q,
            "count": q_counts[q],
            "pct": round(q_counts[q] / tot * 100.0, 1),
            "intensity": round(q_counts[q] / max_q, 2),
            "is_peak": q_counts[q] == max_q and q_counts[q] > 0,
        }
        for q in ("Q1", "Q2", "Q3", "Q4")
    ]
    return rhythm_text, dist


def _format_amt(val_wan: Optional[float]) -> str:
    if val_wan is None:
        return "-"
    if val_wan >= 10000.0:
        return f"{val_wan / 10000.0:,.2f} 亿元（{val_wan:,.2f} 万元）"
    return f"{val_wan:,.2f} 万元"


def _format_amt_short(val_wan: Optional[float]) -> str:
    if val_wan is None:
        return "-"
    if val_wan >= 10000.0:
        return f"{val_wan / 10000.0:,.2f} 亿元"
    return f"{val_wan:,.2f} 万元"


def _build_side_detail_stats(items: Sequence[Mapping[str, Any]], *, partner_side: str, subj_key: str) -> Dict[str, Any]:
    """Aggregate deduplicated project-level stats on either tender side or win side."""
    unique_items: List[Mapping[str, Any]] = []
    seen_groups: set[str] = set()
    for idx, it in enumerate(items):
        gk = str(it.get("_project_group_key") or f"row:{idx}")
        if it.get("_lifecycle_duplicate") and gk in seen_groups:
            continue
        seen_groups.add(gk)
        unique_items.append(it)

    amts: List[float] = []
    dates: List[str] = []
    partners: Dict[str, Dict[str, Any]] = {}
    agents: Dict[str, int] = {}
    seg_counts: Dict[str, int] = {}
    top_projects: List[Dict[str, Any]] = []

    for it in unique_items:
        pub, _ = normalize_date_str(it.get("publishDate") or it.get("biddingPublishTime"))
        if pub != "-":
            dates.append(pub)
        amt_wan = None
        if not it.get("_amount_anomaly"):
            a_raw = it.get("projectAmount") or it.get("biddingProjectAmount") or it.get("biddingWinningVolume")
            amt_wan, _ = parse_clean_amount_wan(a_raw, zero_is_undisclosed=True)
            if amt_wan is not None:
                amts.append(amt_wan)

        p_raw = (
            it.get("biddingWinningInfoList")
            if partner_side == "winners"
            else (it.get("biddingPurchasingInfoList") or it.get("purchasingBidderList"))
        )
        p_names = [n for n in _extract_org_names(p_raw) if normalize_entity_key(n) != subj_key]
        for pn in p_names:
            pk = normalize_entity_key(pn)
            ent = partners.setdefault(pk, {"name": pn, "count": 0, "amount_wan": 0.0, "has_amt": False, "latest": "-"})
            ent["count"] += 1
            if amt_wan is not None:
                ent["amount_wan"] += amt_wan
                ent["has_amt"] = True
            if pub != "-" and (ent["latest"] == "-" or pub > ent["latest"]):
                ent["latest"] = pub
            seg = _classify_org_segment(pn)
            seg_counts[seg] = seg_counts.get(seg, 0) + 1

        for ag in _extract_org_names(it.get("biddingAgentInfoList")):
            agents[ag] = agents.get(ag, 0) + 1

        title = _s(it.get("title") or it.get("biddingAnncTitle"))
        top_projects.append({
            "title": title,
            "date": pub,
            "amount_wan": amt_wan,
            "amount_display": f"{amt_wan:,.2f} 万元" if amt_wan is not None else "-",
            "partner": "、".join(p_names[:2]) if p_names else "-",
        })

    ranked_partners = sorted(partners.values(), key=lambda x: (-x["count"], -x["amount_wan"], x["name"]))
    total_partner_hits = sum(x["count"] for x in ranked_partners)
    max_partner_cnt = ranked_partners[0]["count"] if ranked_partners else 1
    top_partners = [
        {
            "名称": p["name"],
            "合作次数": p["count"],
            "占本侧样本比": f"{p['count'] / total_partner_hits * 100:.1f}%" if total_partner_hits else "-",
            "bar_pct": max(14.0, round(p["count"] / max_partner_cnt * 100.0, 1)),
            "累计披露金额": f"{p['amount_wan']:,.2f} 万元" if p["has_amt"] else "-",
            "最近合作日期": p["latest"],
        }
        for p in ranked_partners[:5]
    ]
    top_agents = [
        {"代理机构": k, "合作次数": v}
        for k, v in sorted(agents.items(), key=lambda x: (-x[1], x[0]))[:3]
    ]
    top_projects = sorted(
        top_projects,
        key=lambda x: (1 if x["amount_wan"] is not None else 0, x["amount_wan"] or 0.0, x["date"]),
        reverse=True,
    )[:5]

    rhythm_text, quarter_dist = _quarter_stats(dates)
    tot_seg = sum(seg_counts.values()) or 1
    seg_list = [
        {"segment": seg, "count": cnt, "pct": round(cnt / tot_seg * 100.0, 1)}
        for seg, cnt in sorted(seg_counts.items(), key=lambda x: (-x[1], x[0]))
    ]

    return {
        "notice_count": len(items),
        "unique_project_count": len(unique_items),
        "disclosed_amount_count": len(amts),
        "sum_amount_wan": round(sum(amts), 2) if amts else None,
        "mean_amount_wan": round(statistics.mean(amts), 2) if amts else None,
        "median_amount_wan": round(statistics.median(amts), 2) if amts else None,
        "max_amount_wan": round(max(amts), 2) if amts else None,
        "rhythm": rhythm_text,
        "quarter_dist": quarter_dist,
        "top_partners": top_partners,
        "partner_total_distinct": len(ranked_partners),
        "partner_cr3_pct": (
            round(sum(p["count"] for p in ranked_partners[:3]) / total_partner_hits * 100.0, 1)
            if total_partner_hits else None
        ),
        "partner_segments": seg_counts,
        "partner_segments_list": seg_list,
        "top_agents": top_agents,
        "representative_projects": top_projects,
    }


def build_dual_bidding_profiles(
    core: Mapping[str, Any],
    *,
    subject_name: str,
    as_of_year: Optional[int] = None,
    search_mode: bool = False,
) -> Dict[str, Any]:
    """Build structured 「招标画像」(Buyer Portrait) & 「中标画像」(Winner Portrait) with visual metrics."""
    year_now = as_of_year or dt.datetime.now().year
    subj_key = normalize_entity_key(subject_name)
    raw_items: List[Mapping[str, Any]] = [x for x in (core.get("raw_bidding_items") or []) if isinstance(x, Mapping)]

    tender_items: List[Mapping[str, Any]] = []
    win_items: List[Mapping[str, Any]] = []
    for it in raw_items:
        side = _classify_item_side(it, subj_key)
        if side == "tender":
            tender_items.append(it)
        elif side == "win":
            win_items.append(it)

    # --- 1. 招标画像（采购方/甲方视角）---
    tender_subj = core.get("tender_subject") or []
    tender_amt = core.get("tender_amount") or []
    tender_area = core.get("tender_area") or []
    tender_trend = core.get("tender_trend") or []
    proc_prod = core.get("proc_product") or []
    proc_area = core.get("proc_area") or []
    planned_rows = core.get("planned_records") or []

    t_subj_source = tender_subj or proc_prod
    t_area_source = tender_area or proc_area
    t_subj_conc = _conc_summary(t_subj_source, 3)
    t_area_conc = _conc_summary(t_area_source, 3)
    t_amt_conc = _conc_summary(tender_amt, 2)
    t_trend = _trend_summary(tender_trend, as_of_year=year_now)
    t_detail = _build_side_detail_stats(tender_items, partner_side="winners", subj_key=subj_key)
    tender_has_data = bool(tender_subj or tender_amt or tender_area or tender_trend or proc_prod or tender_items or planned_rows)

    t_top_subjects = _extract_top_bars(t_subj_source, limit=5)
    t_top_areas = _extract_top_bars(t_area_source, limit=6)
    t_top_amounts = _extract_top_bars(tender_amt, limit=6, order_by_tier=True)

    t_tags: List[str] = []
    if tender_has_data:
        tot_t = int(t_trend.get("total_records") or t_detail["unique_project_count"] or 0)
        if tot_t >= 50:
            t_tags.append("高频规模化采购甲方")
        elif tot_t >= 10:
            t_tags.append("持续对外招标主体")
        elif tot_t > 0:
            t_tags.append("阶段性/零星招标主体")
        if t_subj_conc.get("top_name"):
            t_tags.append(f"核心采购：{t_subj_conc['top_name']}")
        if t_area_conc.get("top_name"):
            if t_area_conc.get("cr_pct", 0) >= 60:
                t_tags.append(f"属地集中采购（{t_area_conc['top_name']}为主）")
            else:
                t_tags.append(f"跨区分散采购（覆盖 {t_area_conc['item_count']} 地区）")
        if planned_rows:
            t_tags.append(f"含 {len(planned_rows)} 项拟建前置需求")
        if t_detail.get("partner_cr3_pct") is not None and t_detail["partner_cr3_pct"] >= 60 and t_detail["partner_total_distinct"] >= 2:
            t_tags.append("核心供应商集中度偏高")

    if not tender_has_data:
        t_positioning = "暂未发现作为采购方的公开招标记录"
        t_narrative = (
            f"在当前公开统计与明细样本中，未检索到「{subject_name}」作为招标/采购方的有效记录，"
            "表明其招投标活动主要集中于投标供应侧，或采购以非公开询比价为主；本报告不臆造采购画像。"
        )
        t_action = "无对外公开招标需求画像，建议转入中标画像侧，围绕其中标项目配套分包与下游客户生态切入。"
    else:
        t_positioning = t_tags[0] if t_tags else "公开招标活跃主体"
        parts_t: List[str] = []
        if t_trend:
            parts_t.append(
                f"「{subject_name}」在采购/招标侧覆盖 {t_trend['years_span']}，全量趋势统计累计 {t_trend['total_records']:,} 项，"
                f"峰值出现在 {t_trend['peak_years']} 年（{t_trend['peak_value']:,} 项），{t_trend['yoy_text']}。"
            )
        elif t_detail["unique_project_count"]:
            parts_t.append(
                f"本次展示明细中识别到「{subject_name}」作为采购/招标方的去重独立项目 {t_detail['unique_project_count']} 个（公告 {t_detail['notice_count']} 条）。"
            )
        if t_subj_conc:
            basis_note = "（按公开全量占比口径）" if t_subj_conc["basis"] == "upstream_share" else "（按返回统计项内合计）"
            parts_t.append(
                f"核心采购需求聚焦于「{'、'.join(t_subj_conc['top_names'])}」，首位标的占比 {t_subj_conc['top_share_display']}，"
                f"前 3 类集中度 CR3 约 {t_subj_conc['cr_pct']:.1f}%{basis_note}。"
            )
        if t_area_conc or t_amt_conc:
            seg_bits = []
            if t_area_conc:
                seg_bits.append(f"招标区域以「{'、'.join(t_area_conc['top_names'])}」为主")
            if t_amt_conc:
                seg_bits.append(f"单笔预算集中于「{t_amt_conc['top_name']}」区间（占比 {t_amt_conc['top_share_display']}）")
            if t_detail["sum_amount_wan"] is not None:
                seg_bits.append(f"本次样本披露招标金额合计 {_format_amt(t_detail['sum_amount_wan'])}（中位数 {_format_amt(t_detail['median_amount_wan'])}）")
            parts_t.append("；".join(seg_bits) + "。")
        if planned_rows:
            devs = [str(r.get("待采设备") or "") for r in planned_rows if r.get("待采设备") not in (None, "", "-")]
            dev_hint = f"，涉及待采设备：{'、'.join(devs[:2])[:40]}" if devs else ""
            parts_t.append(f"此外监测到 {len(planned_rows)} 条拟建审批项目前置信号{dev_hint}，可作为未来 3–9 个月配套采购切入窗口。")
        if t_detail["top_partners"]:
            tp0 = t_detail["top_partners"][0]
            parts_t.append(
                f"样本中主要合作中标方包括「{tp0['名称']}」（出现 {tp0['合作次数']} 次）等 {t_detail['partner_total_distinct']} 家供应商"
                + (f"，常用招标代理含「{t_detail['top_agents'][0]['代理机构']}」" if t_detail["top_agents"] else "")
                + "。"
            )
        t_narrative = "".join(parts_t)
        top_cats = "、".join(t_subj_conc["top_names"][:2]) if t_subj_conc else "主营采购品类"
        plan_bit = f"及 {len(planned_rows)} 项拟建前置项目" if planned_rows else ""
        t_action = f"建议围绕「{top_cats}」高频招标需求{plan_bit}，优先对齐其主力区域与供应商入库门槛，在发标窗口前完成技术标前置对接。"

    t_kpis: List[Dict[str, str]] = []
    if tender_has_data:
        t_kpis = [
            {
                "label": "历史招标总量" if t_trend else "样本招标项目",
                "value": f"{t_trend['total_records']:,} 项" if t_trend else f"{t_detail['unique_project_count']} 个",
                "sub": t_trend["years_span"] if t_trend else f"展示公告 {t_detail['notice_count']} 条",
                "badge": t_trend["yoy_badge"] if t_trend else "明细口径",
                "tone": t_trend["yoy_tone"] if t_trend else "flat",
            },
            {
                "label": "核心采购 CR3",
                "value": f"约 {t_subj_conc['cr_pct']:.1f}%" if t_subj_conc else "-",
                "sub": f"首位：{t_subj_conc['top_name']}（{t_subj_conc['top_share_display']}）" if t_subj_conc else "暂未返回标的分布",
                "badge": "全量占比" if (t_subj_conc and t_subj_conc["basis"] == "upstream_share") else "返回项内",
                "tone": "flat",
            },
            {
                "label": "主力预算区间",
                "value": t_amt_conc["top_name"] if t_amt_conc else _format_amt_short(t_detail["sum_amount_wan"]),
                "sub": (
                    f"占 {t_amt_conc['top_share_display']}"
                    + (f" · 样本披露 {_format_amt_short(t_detail['sum_amount_wan'])}" if t_detail["sum_amount_wan"] is not None else "")
                    if t_amt_conc else (f"样本中位数 {_format_amt_short(t_detail['median_amount_wan'])}" if t_detail["median_amount_wan"] is not None else "样本未披露金额")
                ),
                "badge": "",
                "tone": "flat",
            },
            {
                "label": "拟建前置 / 覆盖区",
                "value": f"拟建 {len(planned_rows)} 项" if planned_rows else (f"覆盖 {t_area_conc['item_count']} 地区" if t_area_conc else "-"),
                "sub": (
                    f"主力地区：{'、'.join(t_area_conc['top_names'][:2])}"
                    + (f"（共{t_area_conc['item_count']}区）" if planned_rows else "")
                    if t_area_conc else "暂未返回地区分布"
                ),
                "badge": "前置窗口" if planned_rows else "",
                "tone": "up" if planned_rows else "flat",
            },
        ]

    tender_kv: Dict[str, str] = {}
    if tender_has_data:
        tender_kv = {
            "甲方角色定位": t_positioning,
            "招标活跃规模与趋势": (
                f"趋势统计 {t_trend['total_records']:,} 项（{t_trend['years_span']}），{t_trend['yoy_text']}"
                if t_trend else f"展示样本去重项目 {t_detail['unique_project_count']} 个（公告 {t_detail['notice_count']} 条）"
            ),
            "核心采购品目（Top 3）": (
                f"{'、'.join(t_subj_conc['top_names'])}（CR3 ≈ {t_subj_conc['cr_pct']:.1f}%）"
                if t_subj_conc else "-"
            ),
            "招标预算与样本金额": (
                f"主流区间 {t_amt_conc['top_name']}（{t_amt_conc['top_share_display']}）"
                + (f"；展示披露合计 {_format_amt(t_detail['sum_amount_wan'])}" if t_detail["sum_amount_wan"] is not None else "")
                if t_amt_conc else (_format_amt(t_detail["sum_amount_wan"]) if t_detail["sum_amount_wan"] is not None else "-")
            ),
            "主要招标区域": (
                f"{'、'.join(t_area_conc['top_names'])}（覆盖 {t_area_conc['item_count']} 个返回地区项）"
                if t_area_conc else "-"
            ),
            "采购节奏与拟建前置信号": f"{t_detail['rhythm']}；拟建项目 {len(planned_rows)} 条",
            "核心合作中标方与代理": (
                "、".join(f"{p['名称']}({p['合作次数']}次)" for p in t_detail["top_partners"][:3])
                if t_detail["top_partners"] else "本次明细样本未披露中标方名单"
            ) + (f"｜常用代理：{t_detail['top_agents'][0]['代理机构']}" if t_detail["top_agents"] else ""),
            "招标情况分析": t_narrative,
        }

    # --- 2. 中标画像（供应商/乙方视角）---
    win_subj = core.get("win_subject") or []
    win_amt = core.get("win_amount") or []
    win_area = core.get("win_area") or []
    win_trend = core.get("win_trend") or []

    w_subj_conc = _conc_summary(win_subj, 3)
    w_area_conc = _conc_summary(win_area, 3)
    w_amt_conc = _conc_summary(win_amt, 2)
    w_trend = _trend_summary(win_trend, as_of_year=year_now)
    w_detail = _build_side_detail_stats(win_items, partner_side="buyers", subj_key=subj_key)
    win_has_data = bool(win_subj or win_amt or win_area or win_trend or win_items)

    w_top_subjects = _extract_top_bars(win_subj, limit=5)
    w_top_areas = _extract_top_bars(win_area, limit=6)
    w_top_amounts = _extract_top_bars(win_amt, limit=6, order_by_tier=True)

    w_tags: List[str] = []
    if win_has_data:
        tot_w = int(w_trend.get("total_records") or w_detail["unique_project_count"] or 0)
        if tot_w >= 100:
            w_tags.append("全国/区域领军型高频中标方")
        elif tot_w >= 20:
            w_tags.append("稳健成长型核心供应商")
        elif tot_w > 0:
            w_tags.append("垂直细分领域中标主体")
        if w_subj_conc.get("top_name"):
            w_tags.append(f"主打标的：{w_subj_conc['top_name']}")
        if w_area_conc.get("top_name"):
            if w_area_conc.get("cr_pct", 0) >= 60:
                w_tags.append(f"区域深耕（{w_area_conc['top_name']}为核心阵地）")
            else:
                w_tags.append(f"多省跨区拓展（覆盖 {w_area_conc['item_count']} 地区）")
        if w_trend.get("momentum") in ("明显扩张", "温和增长"):
            w_tags.append(f"中标态势：{w_trend['momentum']}")
        if w_detail.get("partner_segments"):
            top_seg = max(w_detail["partner_segments"].items(), key=lambda x: x[1])[0]
            w_tags.append(f"主力客群：{top_seg}")

    if not win_has_data:
        w_positioning = "暂未发现作为中标方的公开中标记录"
        w_narrative = (
            f"在当前公开统计与明细样本中，未检索到「{subject_name}」作为中标/供应商的有效记录，"
            "表明其业务形态偏业主采购方或非公开招投标渠道交付；本报告不臆造中标画像。"
        )
        w_action = "无公开中标交付记录，建议聚焦招标画像侧，直接作为采购甲方推进品目与资质匹配。"
    else:
        w_positioning = w_tags[0] if w_tags else "公开中标活跃供应商"
        parts_w: List[str] = []
        if w_trend:
            parts_w.append(
                f"「{subject_name}」在投标/中标侧覆盖 {w_trend['years_span']}，全量趋势统计累计 {w_trend['total_records']:,} 项，"
                f"峰值年份为 {w_trend['peak_years']}（{w_trend['peak_value']:,} 项），{w_trend['yoy_text']}（态势：{w_trend['momentum']}）。"
            )
        elif w_detail["unique_project_count"]:
            parts_w.append(
                f"本次展示明细中识别到「{subject_name}」作为中标/候选方的去重独立项目 {w_detail['unique_project_count']} 个（公告 {w_detail['notice_count']} 条）。"
            )
        if w_subj_conc:
            basis_note = "（按公开全量占比口径）" if w_subj_conc["basis"] == "upstream_share" else "（按返回统计项内合计）"
            parts_w.append(
                f"主要中标品类为「{'、'.join(w_subj_conc['top_names'])}」，首位中标标的占比 {w_subj_conc['top_share_display']}，"
                f"CR3 约 {w_subj_conc['cr_pct']:.1f}%{basis_note}。"
            )
        if w_area_conc or w_amt_conc or w_detail["sum_amount_wan"] is not None:
            w_bits = []
            if w_area_conc:
                w_bits.append(f"中标区域重心位于「{'、'.join(w_area_conc['top_names'])}」（区域 CR3 约 {w_area_conc['cr_pct']:.1f}%）")
            if w_amt_conc:
                w_bits.append(f"项目体量集中于「{w_amt_conc['top_name']}」（{w_amt_conc['top_share_display']}）")
            if w_detail["sum_amount_wan"] is not None:
                w_bits.append(f"展示样本已披露中标金额合计 {_format_amt(w_detail['sum_amount_wan'])}，单笔中位数 {_format_amt(w_detail['median_amount_wan'])}，最高单笔 {_format_amt(w_detail['max_amount_wan'])}")
            parts_w.append("；".join(w_bits) + "。")
        if w_detail["top_partners"]:
            wp0 = w_detail["top_partners"][0]
            seg_txt = ""
            if w_detail["partner_segments"]:
                top_seg, _ = max(w_detail["partner_segments"].items(), key=lambda x: x[1])
                seg_txt = f"，客群结构以「{top_seg}」占比最高"
            parts_w.append(
                f"样本覆盖 {w_detail['partner_total_distinct']} 家甲方客户，代表采购方含「{wp0['名称']}」（{wp0['合作次数']} 次）{seg_txt}。"
            )
        w_narrative = "".join(parts_w)
        top_wins = "、".join(w_subj_conc["top_names"][:2]) if w_subj_conc else "核心优势项目"
        seg_hint = (
            max(w_detail["partner_segments"].items(), key=lambda x: x[1])[0]
            if w_detail["partner_segments"] else "主力甲方客户群"
        )
        w_action = f"可结合其在「{top_wins}」领域的中标记录和「{seg_hint}」客户的采购记录，核查项目是否允许分包或联合投标。"

    w_kpis: List[Dict[str, str]] = []
    if win_has_data:
        _SEG_SHORT = {
            "政府/医院/高校及事业单位": "政医高校/事业",
            "央国企/大型公用集团": "央国企/公用",
            "产业/民营及市场化企业": "产业/市场化企业",
        }
        top_seg_lbl = (
            max(w_detail["partner_segments"].items(), key=lambda x: x[1])[0]
            if w_detail["partner_segments"] else "样本未归类客群"
        )
        top_seg_short = _SEG_SHORT.get(top_seg_lbl, top_seg_lbl)
        w_kpis = [
            {
                "label": "历史中标总量" if w_trend else "样本中标项目",
                "value": f"{w_trend['total_records']:,} 项" if w_trend else f"{w_detail['unique_project_count']} 个",
                "sub": w_trend["years_span"] if w_trend else f"展示公告 {w_detail['notice_count']} 条",
                "badge": w_trend["yoy_badge"] if w_trend else "明细口径",
                "tone": w_trend["yoy_tone"] if w_trend else "flat",
            },
            {
                "label": "优势标的 CR3",
                "value": f"约 {w_subj_conc['cr_pct']:.1f}%" if w_subj_conc else "-",
                "sub": f"首位：{w_subj_conc['top_name']}（{w_subj_conc['top_share_display']}）" if w_subj_conc else "暂未返回标的分布",
                "badge": "全量占比" if (w_subj_conc and w_subj_conc["basis"] == "upstream_share") else "返回项内",
                "tone": "flat",
            },
            {
                "label": "主力中标体量",
                "value": w_amt_conc["top_name"] if w_amt_conc else _format_amt_short(w_detail["sum_amount_wan"]),
                "sub": (
                    f"占 {w_amt_conc['top_share_display']}"
                    + (f" · 样本中位数 {_format_amt_short(w_detail['median_amount_wan'])}" if w_detail["median_amount_wan"] is not None else "")
                    if w_amt_conc else (f"单笔最高 {_format_amt_short(w_detail['max_amount_wan'])}" if w_detail["max_amount_wan"] is not None else "样本未披露金额")
                ),
                "badge": "",
                "tone": "flat",
            },
            {
                "label": "区域版图 / 客群",
                "value": f"覆盖 {w_area_conc['item_count']} 地区" if w_area_conc else f"{w_detail['partner_total_distinct']} 家甲方",
                "sub": f"核心：{w_area_conc['top_name']} · {top_seg_short}" if w_area_conc else top_seg_short,
                "badge": f"区域CR3≈{w_area_conc['cr_pct']:.0f}%" if w_area_conc else "",
                "tone": "flat",
            },
        ]

    win_kv: Dict[str, str] = {}
    if win_has_data:
        win_kv = {
            "乙方角色定位": w_positioning,
            "中标体量与增长态势": (
                f"趋势统计 {w_trend['total_records']:,} 项（{w_trend['years_span']}），{w_trend['yoy_text']}（态势：{w_trend['momentum']}）"
                if w_trend else f"展示样本去重项目 {w_detail['unique_project_count']} 个（公告 {w_detail['notice_count']} 条）"
            ),
            "核心优势标的（Top 3）": (
                f"{'、'.join(w_subj_conc['top_names'])}（CR3 ≈ {w_subj_conc['cr_pct']:.1f}%）"
                if w_subj_conc else "-"
            ),
            "中标规模与样本金额": (
                f"主力区间 {w_amt_conc['top_name']}（{w_amt_conc['top_share_display']}）"
                + (f"；展示披露合计 {_format_amt(w_detail['sum_amount_wan'])}（中位数 {_format_amt(w_detail['median_amount_wan'])}）" if w_detail["sum_amount_wan"] is not None else "")
                if w_amt_conc else (_format_amt(w_detail["sum_amount_wan"]) if w_detail["sum_amount_wan"] is not None else "-")
            ),
            "中标区域版图": (
                f"{'、'.join(w_area_conc['top_names'])}（CR3 ≈ {w_area_conc['cr_pct']:.1f}%，返回 {w_area_conc['item_count']} 地区）"
                if w_area_conc else "-"
            ),
            "核心大客户甲方与客群特征": (
                "、".join(f"{p['名称']}({p['合作次数']}次)" for p in w_detail["top_partners"][:3])
                if w_detail["top_partners"] else "本次明细样本未披露明确甲方名称"
            ) + (
                f"｜主力客群：{max(w_detail['partner_segments'].items(), key=lambda x: x[1])[0]}"
                if w_detail["partner_segments"] else ""
            ),
            "中标时间节奏": w_detail["rhythm"],
            "中标情况分析": w_narrative,
        }

    # --- 3. 双视角协同研判与力量对比 ---
    tw_n = int(t_trend.get("total_records") or t_detail["unique_project_count"] or 0)
    wn_n = int(w_trend.get("total_records") or w_detail["unique_project_count"] or 0)
    t_basis = "全量趋势口径" if t_trend else "展示样本去重项目"
    w_basis = "全量趋势口径" if w_trend else "展示样本去重项目"
    sum_both = tw_n + wn_n
    t_pct = round(tw_n / sum_both * 100.0, 1) if sum_both > 0 else 0.0
    w_pct = round(100.0 - t_pct, 1) if sum_both > 0 else 0.0

    if search_mode:
        dual_type = "行业/市场标讯全景视角"
        dual_summary = "当前为招投标市场关键词检索模式，侧重行业发标活跃度、区域热力与主要采购方格局识别。"
    elif tender_has_data and win_has_data:
        if wn_n >= max(3, tw_n * 2):
            dual_type = "中标供应主导 + 配套对外招标（链主/集成商特征）"
            dual_summary = (
                f"「{subject_name}」在招投标市场以中标交付为主力（中标 {wn_n:,} 项 vs 招标 {tw_n:,} 项），"
                "同时围绕自身项目与产线需求持续对外招标采购关键器件/分包服务，具备「向下游交付方案 + 向上游释放采购」的双重商业切入价值。"
            )
        elif tw_n >= max(3, wn_n * 2):
            dual_type = "对外招标主导型甲方（兼有少量中标输出）"
            dual_summary = (
                f"「{subject_name}」以对外招标发包为主导（招标 {tw_n:,} 项 vs 中标 {wn_n:,} 项），"
                "核心商机在于围绕其高频采购品类、拟建项目与常用代理渠道开展供应商准入与方案对接。"
            )
        else:
            dual_type = "招中标双向均衡活跃型主体"
            dual_summary = (
                f"「{subject_name}」兼具对外招标（{tw_n:,} 项，约 {t_pct:.1f}%）与对外中标（{wn_n:,} 项，约 {w_pct:.1f}%）双重高频记录，"
                "既可作为核心甲方开展供应链配套切入，也可作为大型总包/解决方案伙伴探索联合体与生态协同。"
            )
    elif win_has_data:
        dual_type = "纯中标/供应主导型主体"
        dual_summary = f"「{subject_name}」公开标讯高度集中于中标/投标侧，适合重点围绕其核心大客户生态、中标项目配套分包及竞对对标切入。"
    elif tender_has_data:
        dual_type = "纯招标/采购主导型甲方"
        dual_summary = f"「{subject_name}」公开标讯集中于招标与采购侧，适合直接作为目标采购甲方开展品目匹配与周期跟踪。"
    else:
        dual_type = "公开招投标样本稀缺"
        dual_summary = "当前公开招投标统计与明细记录为空，暂不形成招中标双侧画像。"

    return {
        "subject_name": subject_name,
        "dual_role_type": dual_type,
        "dual_role_summary": dual_summary,
        "dual_balance": {
            "tender_total": tw_n,
            "win_total": wn_n,
            "tender_pct": t_pct,
            "win_pct": w_pct,
            "tender_basis": t_basis,
            "win_basis": w_basis,
            "comparable": (bool(t_trend) == bool(w_trend)) and sum_both > 0,
        },
        "tender_profile": {
            "has_data": tender_has_data,
            "role_positioning": t_positioning,
            "tags": t_tags,
            "summary": t_narrative,
            "action_takeaway": t_action,
            "kpi_tiles": t_kpis,
            "top_subjects": t_top_subjects,
            "top_areas": t_top_areas,
            "top_amounts": t_top_amounts,
            "kv": tender_kv,
            "trend": t_trend,
            "subject_conc": t_subj_conc,
            "area_conc": t_area_conc,
            "amount_conc": t_amt_conc,
            "detail_stats": t_detail,
            "planned_count": len(planned_rows),
        },
        "win_profile": {
            "has_data": win_has_data,
            "role_positioning": w_positioning,
            "tags": w_tags,
            "summary": w_narrative,
            "action_takeaway": w_action,
            "kpi_tiles": w_kpis,
            "top_subjects": w_top_subjects,
            "top_areas": w_top_areas,
            "top_amounts": w_top_amounts,
            "kv": win_kv,
            "trend": w_trend,
            "subject_conc": w_subj_conc,
            "area_conc": w_area_conc,
            "amount_conc": w_amt_conc,
            "detail_stats": w_detail,
        },
    }


# --------------------------------------------------------------------------- #
# Rich Visual HTML / Inline SVG / Markdown Renderers
# --------------------------------------------------------------------------- #

_AMOUNT_COLORS_TENDER = ("#93c5fd", "#60a5fa", "#3b82f6", "#1d4ed8", "#0f3a6e", "#172554")
_AMOUNT_COLORS_WIN = ("#a5f3fc", "#67e8f9", "#22d3ee", "#06b6d4", "#0284c7", "#0369a1")
_SEG_COLORS = ("#0f3a6e", "#0284c7", "#14b8a6", "#64748b")


def render_dual_portrait_css(*, variant: str = "radar") -> str:
    """Return crisp, self-contained CSS for the rich Dual Portrait module."""
    # Unified institutional report radius & palette alignment
    if variant == "report":
        return """
.dp-wrap{margin:10px 0 18px;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;}
.dp-hero{background:#f7faff;border:1px solid #cbd9ea;border-left:4px solid #003b71;border-radius:6px;padding:13px 15px;margin-bottom:14px;}
.dp-hero-top{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;}
.dp-role-pill{display:inline-flex;align-items:center;gap:6px;background:#003b71;color:#fff;padding:3px 11px;border-radius:4px;font-size:12px;font-weight:700;}
.dp-hero-desc{font-size:12.5px;color:#334155;line-height:1.65;margin:4px 0 10px;}
.dp-balance{background:#fff;border:1px solid #d5e2f2;border-radius:6px;padding:10px 12px;}
.dp-bal-head{display:flex;justify-content:space-between;font-size:11.5px;font-weight:700;margin-bottom:6px;gap:8px;flex-wrap:wrap;}
.dp-bal-t{color:#003b71;} .dp-bal-w{color:#0284c7;}
.dp-bal-bar{display:flex;height:13px;border-radius:999px;overflow:hidden;background:#e2e8f0;}
.dp-bal-seg-t{background:linear-gradient(90deg,#0b2952,#1e5a9c);height:100%;}
.dp-bal-seg-w{background:linear-gradient(90deg,#0284c7,#38bdf8);height:100%;}
.dp-bal-foot{font-size:10.5px;color:#64748b;margin-top:4px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;}
.dp-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:stretch;}
.dp-card{background:#fff;border:1px solid #cbd9ea;border-radius:6px;overflow:hidden;display:flex;flex-direction:column;break-inside:avoid;}
.dp-card-head{padding:12px 14px;color:#fff;}
.dp-card-t .dp-card-head{background:linear-gradient(120deg,#0b2952,#1a4b84);}
.dp-card-w .dp-card-head{background:linear-gradient(120deg,#035388,#0284c7);}
.dp-side-row{display:flex;justify-content:space-between;align-items:center;gap:8px;}
.dp-side-title{font-size:15px;font-weight:800;letter-spacing:0.2px;}
.dp-side-badge{background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.32);padding:2px 9px;border-radius:999px;font-size:10.5px;font-weight:600;white-space:nowrap;}
.dp-side-sub{font-size:11.5px;opacity:.92;margin-top:3px;}
.dp-tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px;}
.dp-tag{background:rgba(255,255,255,.16);color:#fff;padding:2px 8px;border-radius:999px;font-size:10.5px;}
.dp-card-body{padding:12px 14px;display:flex;flex-direction:column;gap:12px;flex:1;}
.dp-kpis{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;}
.dp-kpi{background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:8px 10px;}
.dp-kpi-top{display:flex;justify-content:space-between;align-items:center;gap:4px;}
.dp-kpi-lbl{font-size:10.5px;color:#64748b;font-weight:600;}
.dp-kpi-val{font-size:16px;font-weight:800;color:#0f172a;margin:2px 0;line-height:1.25;}
.dp-card-t .dp-kpi-val{color:#003b71;}
.dp-card-w .dp-kpi-val{color:#0369a1;}
.dp-kpi-sub{font-size:10.5px;color:#64748b;line-height:1.35;}
.dp-pill{display:inline-block;padding:1px 6px;border-radius:999px;font-size:10px;font-weight:700;white-space:nowrap;}
.dp-pill-up{background:#dcfce7;color:#166534;}
.dp-pill-down{background:#fef3c7;color:#92400e;}
.dp-pill-flat{background:#e2e8f0;color:#475569;}
.dp-block{border-top:1px dashed #e2e8f0;padding-top:9px;}
.dp-block-title{font-size:11.5px;font-weight:700;color:#1e293b;margin-bottom:7px;display:flex;justify-content:space-between;align-items:center;}
.dp-block-hint{font-size:10px;font-weight:500;color:#64748b;}
.dp-bar-list{display:flex;flex-direction:column;gap:6px;}
.dp-bar-item{display:grid;grid-template-columns:18px minmax(88px,1.25fr) 1.5fr auto;gap:7px;align-items:center;font-size:11px;}
.dp-rank{width:18px;height:18px;border-radius:4px;background:#e8f1fb;color:#003b71;font-size:10px;font-weight:800;display:flex;align-items:center;justify-content:center;}
.dp-rank-1{background:#003b71;color:#fff;}
.dp-card-w .dp-rank-1{background:#0284c7;color:#fff;}
.dp-bar-name{color:#1e293b;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.dp-track{height:8px;background:#edf2f7;border-radius:999px;overflow:hidden;}
.dp-fill-t{height:100%;border-radius:999px;background:linear-gradient(90deg,#1e5a9c,#0f3a6e);}
.dp-fill-w{height:100%;border-radius:999px;background:linear-gradient(90deg,#38bdf8,#0284c7);}
.dp-bar-val{font-size:10.5px;color:#334155;font-weight:600;white-space:nowrap;text-align:right;}
.dp-stack-bar{display:flex;height:12px;border-radius:999px;overflow:hidden;background:#e2e8f0;margin-bottom:6px;}
.dp-legend{display:flex;flex-wrap:wrap;gap:6px 10px;font-size:10.5px;color:#334155;}
.dp-leg-item{display:inline-flex;align-items:center;gap:4px;}
.dp-dot{width:8px;height:8px;border-radius:2px;display:inline-block;}
.dp-chips{display:flex;flex-wrap:wrap;gap:6px;}
.dp-chip{background:#f1f5f9;border:1px solid #dbe4f0;border-radius:6px;padding:3px 8px;font-size:10.5px;color:#1e293b;display:inline-flex;align-items:center;gap:5px;}
.dp-chip strong{color:#003b71;}
.dp-card-w .dp-chip strong{color:#0369a1;}
.dp-quarters{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:6px;}
.dp-q{border:1px solid #dbe4f0;border-radius:6px;padding:4px 6px;text-align:center;font-size:10.5px;background:#f8fafc;}
.dp-q-peak{border-color:#0284c7;background:#e0f2fe;font-weight:700;color:#0369a1;}
.dp-callout{background:#f8fafc;border-left:3px solid #003b71;border-radius:6px;padding:8px 10px;font-size:11.5px;color:#334155;line-height:1.55;}
.dp-card-w .dp-callout{border-left-color:#0284c7;}
.dp-action{background:#eff6ff;border:1px solid #bfdbfe;border-radius:6px;padding:7px 10px;font-size:11px;color:#1e3a8a;line-height:1.5;}
.dp-empty{padding:18px 14px;font-size:12px;color:#64748b;line-height:1.65;}
.dp-micro-note{margin-top:6px;font-size:10.5px;color:#64748b;line-height:1.48;background:#f8fafc;border-radius:5px;padding:4px 8px;border-left:2px solid #cbd5e1;}
.dp-svg-val{fill:#334155;} .dp-svg-yr{fill:#64748b;} .dp-svg-axis{stroke:#cbd5e1;}
@media (max-width:860px){.dp-grid{grid-template-columns:1fr;}}
@media print{.dp-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}.dp-card{break-inside:avoid;}}
"""
    # variant == "radar" (supports light & theme-dark CSS variables + interactive mode switch)
    return """
.dp-hero{background:var(--bg);border:1px solid var(--border);border-left:5px solid var(--navy);border-radius:10px;padding:13px 15px;margin-bottom:14px;}
.dp-hero-top{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:6px;}
.dp-role-pill{display:inline-flex;align-items:center;gap:6px;background:var(--navy);color:#fff;padding:4px 12px;border-radius:999px;font-size:12px;font-weight:700;}
.dp-tabs{display:inline-flex;background:var(--card);border:1px solid var(--border);border-radius:8px;padding:3px;gap:3px;}
.dp-tab{border:none;background:transparent;color:var(--muted);padding:5px 11px;border-radius:6px;font-size:11.5px;font-weight:600;cursor:pointer;}
.dp-tab.active{background:var(--navy);color:#fff;}
.dp-hero-desc{font-size:12.5px;color:var(--ink);line-height:1.6;margin:4px 0 10px;}
.dp-balance{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:10px 12px;}
.dp-bal-head{display:flex;justify-content:space-between;font-size:12px;font-weight:700;margin-bottom:6px;gap:8px;flex-wrap:wrap;}
.dp-bal-t{color:#0f3a6e;} body.theme-dark .dp-bal-t{color:#93c5fd;}
.dp-bal-w{color:#0284c7;} body.theme-dark .dp-bal-w{color:#38bdf8;}
.dp-bal-bar{display:flex;height:14px;border-radius:999px;overflow:hidden;background:var(--border);}
.dp-bal-seg-t{background:linear-gradient(90deg,#0b2952,#1e5a9c);height:100%;}
.dp-bal-seg-w{background:linear-gradient(90deg,#0284c7,#38bdf8);height:100%;}
.dp-bal-foot{font-size:11px;color:var(--muted);margin-top:5px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;}
.dp-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:stretch;}
.dp-grid.mode-tender{grid-template-columns:1fr;} .dp-grid.mode-tender .dp-card-w{display:none;}
.dp-grid.mode-win{grid-template-columns:1fr;} .dp-grid.mode-win .dp-card-t{display:none;}
.dp-card{background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;display:flex;flex-direction:column;}
.dp-card-head{padding:13px 15px;color:#fff;}
.dp-card-t .dp-card-head{background:linear-gradient(120deg,#0b2952,#1d4e89);}
.dp-card-w .dp-card-head{background:linear-gradient(120deg,#035388,#0284c7);}
.dp-side-row{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;}
.dp-side-title{font-size:15.5px;font-weight:800;}
.dp-side-badge{background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.32);padding:2px 9px;border-radius:999px;font-size:11px;font-weight:600;white-space:nowrap;}
.dp-side-sub{font-size:12px;opacity:.92;margin-top:3px;}
.dp-tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px;}
.dp-tag{background:rgba(255,255,255,.16);color:#fff;padding:2px 9px;border-radius:999px;font-size:11px;}
.dp-card-body{padding:13px 15px;display:flex;flex-direction:column;gap:12px;flex:1;}
.dp-kpis{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;}
.dp-kpi{background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:9px 11px;}
.dp-kpi-top{display:flex;justify-content:space-between;align-items:center;gap:4px;}
.dp-kpi-lbl{font-size:11px;color:var(--muted);font-weight:600;}
.dp-kpi-val{font-size:17px;font-weight:800;color:var(--ink);margin:3px 0 2px;line-height:1.25;}
.dp-card-t .dp-kpi-val{color:#0f3a6e;} body.theme-dark .dp-card-t .dp-kpi-val{color:#93c5fd;}
.dp-card-w .dp-kpi-val{color:#0284c7;} body.theme-dark .dp-card-w .dp-kpi-val{color:#38bdf8;}
.dp-kpi-sub{font-size:11px;color:var(--muted);line-height:1.35;}
.dp-pill{display:inline-block;padding:1px 7px;border-radius:999px;font-size:10px;font-weight:700;white-space:nowrap;}
.dp-pill-up{background:#dcfce7;color:#166534;}
.dp-pill-down{background:#fef3c7;color:#92400e;}
.dp-pill-flat{background:var(--badge);color:var(--badge-fg);}
.dp-block{border-top:1px dashed var(--border);padding-top:10px;}
.dp-block-title{font-size:12px;font-weight:700;color:var(--ink);margin-bottom:7px;display:flex;justify-content:space-between;align-items:center;gap:6px;}
.dp-block-hint{font-size:10.5px;font-weight:500;color:var(--muted);}
.dp-bar-list{display:flex;flex-direction:column;gap:7px;}
.dp-bar-item{display:grid;grid-template-columns:20px minmax(92px,1.25fr) 1.55fr auto;gap:8px;align-items:center;font-size:11.5px;}
.dp-rank{width:20px;height:20px;border-radius:5px;background:var(--badge);color:var(--badge-fg);font-size:10.5px;font-weight:800;display:flex;align-items:center;justify-content:center;}
.dp-rank-1{background:#0f3a6e;color:#fff;}
.dp-card-w .dp-rank-1{background:#0284c7;color:#fff;}
.dp-bar-name{color:var(--ink);font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.dp-track{height:9px;background:var(--bg);border:1px solid var(--border);border-radius:999px;overflow:hidden;}
.dp-fill-t{height:100%;border-radius:999px;background:linear-gradient(90deg,#2563eb,#0f3a6e);}
.dp-fill-w{height:100%;border-radius:999px;background:linear-gradient(90deg,#38bdf8,#0284c7);}
.dp-bar-val{font-size:11px;color:var(--muted);font-weight:600;white-space:nowrap;text-align:right;}
.dp-stack-bar{display:flex;height:13px;border-radius:999px;overflow:hidden;background:var(--border);margin-bottom:7px;}
.dp-legend{display:flex;flex-wrap:wrap;gap:6px 12px;font-size:11px;color:var(--ink);}
.dp-leg-item{display:inline-flex;align-items:center;gap:5px;}
.dp-dot{width:9px;height:9px;border-radius:2px;display:inline-block;}
.dp-chips{display:flex;flex-wrap:wrap;gap:6px;}
.dp-chip{background:var(--bg);border:1px solid var(--border);border-radius:7px;padding:4px 9px;font-size:11px;color:var(--ink);display:inline-flex;align-items:center;gap:5px;}
.dp-chip strong{color:var(--accent);}
.dp-quarters{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:7px;}
.dp-q{border:1px solid var(--border);border-radius:6px;padding:5px 6px;text-align:center;font-size:11px;background:var(--bg);color:var(--muted);}
.dp-q-peak{border-color:var(--accent);background:var(--badge);font-weight:700;color:var(--badge-fg);}
.dp-callout{background:var(--bg);border-left:3px solid #0f3a6e;border-radius:7px;padding:9px 12px;font-size:12px;color:var(--ink);line-height:1.58;}
.dp-card-w .dp-callout{border-left-color:#0284c7;}
.dp-action{background:var(--badge);border:1px solid var(--border);border-radius:7px;padding:8px 11px;font-size:11.5px;color:var(--badge-fg);line-height:1.5;}
.dp-empty{padding:20px 15px;font-size:12.5px;color:var(--muted);line-height:1.65;}
.dp-micro-note{margin-top:6px;font-size:11px;color:var(--muted);line-height:1.5;background:var(--bg);border-radius:6px;padding:5px 9px;border-left:2px solid var(--border);}
.dp-svg-val{fill:var(--ink);} .dp-svg-yr{fill:var(--muted);} .dp-svg-axis{stroke:var(--border);}
@media (max-width:960px){.dp-grid{grid-template-columns:1fr;}}
"""


def _render_mini_trend_svg(trend: Mapping[str, Any], *, bar_color: str, peak_color: str) -> str:
    bars = trend.get("bars") or []
    if not bars:
        return ""
    w = 360
    h = 104
    n = len(bars)
    pad_l, pad_r, pad_t, pad_b = 12, 12, 20, 24
    chart_w = w - pad_l - pad_r
    chart_h = h - pad_t - pad_b
    slot = chart_w / max(1, n)
    bw = min(30.0, max(12.0, slot * 0.56))

    svg_parts = [
        f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-height:108px;display:block;overflow:visible;" xmlns="http://www.w3.org/2000/svg">',
        f'<line class="dp-svg-axis" x1="{pad_l}" y1="{h - pad_b}" x2="{w - pad_r}" y2="{h - pad_b}" stroke="#cbd5e1" stroke-width="1"/>',
    ]
    shown_years, shown_counts = [], []
    for idx, b in enumerate(bars):
        bh = max(4.0, chart_h * (float(b.get("height_pct") or 10.0) / 100.0))
        cx = pad_l + idx * slot + slot / 2.0
        x = cx - bw / 2.0
        y = (h - pad_b) - bh
        is_peak = bool(b.get("is_peak"))
        is_partial = bool(b.get("is_partial"))
        fill = peak_color if is_peak else bar_color
        opacity = "0.52" if is_partial else ("1" if is_peak else "0.85")
        stroke = f' stroke="{bar_color}" stroke-width="1.2" stroke-dasharray="3,2"' if is_partial else ""
        svg_parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{fill}" opacity="{opacity}"{stroke}/>'
        )
        cnt_lbl = _fmt_int_display(b.get("count"))
        val_attr = f'fill="{peak_color}"' if is_peak else 'class="dp-svg-val"'
        svg_parts.append(
            f'<text x="{cx:.1f}" y="{max(11.0, y - 4):.1f}" text-anchor="middle" font-size="9.5" font-weight="{"700" if is_peak else "600"}" {val_attr}>{_esc(cnt_lbl)}</text>'
        )
        year = str(b.get("year") or "")
        yr_lbl = year + ("*" if is_partial else "")
        shown_years.append(year + ("（截至采集日）" if is_partial else ""))
        shown_counts.append(cnt_lbl)
        svg_parts.append(
            f'<text class="dp-svg-yr" x="{cx:.1f}" y="{h - 8}" text-anchor="middle" font-size="9.5">{_esc(yr_lbl)}</text>'
        )
    svg_parts.append("</svg>")
    return describe_svg("".join(svg_parts), {
        "type": "line", "unit": "次", "x": shown_years, "series": [{"data": shown_counts}],
    })


def _render_portrait_side_card(
    profile: Mapping[str, Any],
    *,
    is_tender: bool,
) -> str:
    side_cls = "dp-card-t" if is_tender else "dp-card-w"
    title = "招标画像 · 甲方/采购方视角" if is_tender else "中标画像 · 乙方/供应方视角"
    side_badge = "甲方发包与采购需求" if is_tender else "乙方竞标与供应能力"
    bar_fill_cls = "dp-fill-t" if is_tender else "dp-fill-w"
    amt_palette = _AMOUNT_COLORS_TENDER if is_tender else _AMOUNT_COLORS_WIN
    svg_bar_col = "#1e5a9c" if is_tender else "#0284c7"
    svg_peak_col = "#d97706" if is_tender else "#0f766e"
    has_data = bool(profile.get("has_data"))

    if not has_data:
        return (
            f'<article class="dp-card {side_cls}">'
            f'<div class="dp-card-head">'
            f'<div class="dp-side-row"><div class="dp-side-title">{_esc(title)}</div>'
            f'<span class="dp-side-badge">暂无公开记录</span></div>'
            f'<div class="dp-side-sub">{_esc(profile.get("role_positioning") or side_badge)}</div>'
            f'</div>'
            f'<div class="dp-empty">'
            f'<p style="margin:0 0 8px;">{highlight_conclusion_html(profile.get("summary") or "当前公开统计与明细样本中暂未检索到本侧有效记录。")}</p>'
            f'<div class="dp-action"><strong>建议方向：</strong>{highlight_conclusion_html(profile.get("action_takeaway") or "-")}</div>'
            f'</div>'
            f'</article>'
        )

    tags = [str(t) for t in (profile.get("tags") or []) if str(t).strip()]
    tags_html = "".join(f'<span class="dp-tag">{_esc(t)}</span>' for t in tags[:5])

    # 1. 4-KPI Mini Grid
    kpi_tiles = profile.get("kpi_tiles") or []
    kpis_html = ""
    if kpi_tiles:
        tile_parts = []
        for tile in kpi_tiles[:4]:
            badge = str(tile.get("badge") or "").strip()
            tone = str(tile.get("tone") or "flat")
            pill_cls = {"up": "dp-pill-up", "down": "dp-pill-down"}.get(tone, "dp-pill-flat")
            badge_html = f'<span class="dp-pill {pill_cls}">{_esc(badge)}</span>' if badge else ""
            tile_parts.append(
                '<div class="dp-kpi">'
                f'<div class="dp-kpi-top"><span class="dp-kpi-lbl">{_esc(tile.get("label"))}</span>{badge_html}</div>'
                f'<div class="dp-kpi-val">{_esc(tile.get("value"))}</div>'
                f'<div class="dp-kpi-sub">{_esc(tile.get("sub"))}</div>'
                '</div>'
            )
        kpis_html = f'<div class="dp-kpis">{"".join(tile_parts)}</div>'

    # 2. Top 5 Subjects Horizontal Bars
    top_subjects = profile.get("top_subjects") or []
    subj_html = ""
    if top_subjects:
        subj_title = "核心采购 / 招标品目排行（Top 5）" if is_tender else "核心中标优势标的排行（Top 5）"
        subj_conc = profile.get("subject_conc") or {}
        basis_hint = "公开全量占比" if subj_conc.get("basis") == "upstream_share" else "返回项内分布"
        rows_s = []
        for idx, it in enumerate(top_subjects[:5], start=1):
            rk_cls = "dp-rank dp-rank-1" if idx == 1 else "dp-rank"
            rows_s.append(
                '<div class="dp-bar-item">'
                f'<span class="{rk_cls}">{idx}</span>'
                f'<span class="dp-bar-name" title="{_esc(it["name"])}">{_esc(it["name"])}</span>'
                f'<div class="dp-track"><div class="{bar_fill_cls}" style="width:{float(it.get("bar_pct") or 10):.1f}%;"></div></div>'
                f'<span class="dp-bar-val">{_esc(it.get("count_display"))}项 · {_esc(it.get("share_display"))}</span>'
                '</div>'
            )
        subj_note = (
            '<div class="dp-micro-note">注：CR3 为前 3 大品目合计占比。大型综合集团采购/中标品目高度分散，CR3 偏低反映业务多元化而非数据缺失；“公开全量占比”按全量历史标的计算，故 Top 5 之和通常小于 100%。</div>'
            if subj_conc.get("basis") == "upstream_share"
            else '<div class="dp-micro-note">注：此处占比基于公开登记记录统计项内部计算，用于观察核心品类排序结构。</div>'
        )
        subj_html = (
            '<div class="dp-block">'
            f'<div class="dp-block-title"><span>{subj_title}</span><span class="dp-block-hint">{basis_hint}</span></div>'
            f'<div class="dp-bar-list">{"".join(rows_s)}</div>'
            f'{subj_note}'
            '</div>'
        )

    # 3. Yearly Trend Mini SVG + Quarter Cadence
    trend = profile.get("trend") or {}
    detail = profile.get("detail_stats") or {}
    trend_svg = _render_mini_trend_svg(trend, bar_color=svg_bar_col, peak_color=svg_peak_col)
    q_dist = detail.get("quarter_dist") or []
    trend_html = ""
    if trend_svg or q_dist:
        t_title = "年度招标发包趋势与节奏" if is_tender else "年度中标趋势与发标节奏"
        t_hint_bits = []
        if trend.get("peak_years"):
            t_hint_bits.append(f"峰值 {trend['peak_years']}年({trend.get('peak_value', 0):,})")
        if trend.get("partial_year"):
            t_hint_bits.append(f"*{trend['partial_year']}年截至当前")
        q_html = ""
        if q_dist:
            q_cells = "".join(
                f'<div class="dp-q{" dp-q-peak" if q.get("is_peak") else ""}">'
                f'<div>{_esc(q["q"])}</div><div><strong>{q["count"]}</strong>条 ({q["pct"]:.0f}%)</div></div>'
                for q in q_dist
            )
            q_html = (
                f'<div class="dp-quarters">{q_cells}</div>'
                '<div class="dp-micro-note">注：上方年度柱图来自公开全量历史趋势（带 * 为截至当前的不完整年度，已剔除同比计算）；下方 Q1–Q4 季度节奏仅统计本次抽样明细日期，不代表全量历史季节分布。</div>'
            )
        elif trend.get("partial_year"):
            q_html = f'<div class="dp-micro-note">注：标注 * 的 {trend["partial_year"]} 年为截至报告生成日的不完整年度，已自动剔除同比计算，避免误判为业绩滑坡。</div>'
        trend_html = (
            '<div class="dp-block">'
            f'<div class="dp-block-title"><span>{t_title}</span><span class="dp-block-hint">{" · ".join(t_hint_bits) or "样本日期节奏"}</span></div>'
            f'{trend_svg}{q_html}'
            '</div>'
        )

    # 4. Amount Tier Stacked Bar + Regional Heat Chips
    top_amounts = profile.get("top_amounts") or []
    top_areas = profile.get("top_areas") or []
    struct_html = ""
    if top_amounts or top_areas:
        parts_st = []
        if top_amounts:
            segs = []
            legs = []
            for idx, a in enumerate(top_amounts[:6]):
                col = amt_palette[idx % len(amt_palette)]
                w_pct = max(2.0, float(a.get("seg_pct") or 0.0))
                segs.append(f'<div style="width:{w_pct:.1f}%;background:{col};" title="{_esc(a["name"])} {_esc(a["share_display"])}"></div>')
                legs.append(
                    f'<span class="dp-leg-item"><i class="dp-dot" style="background:{col};"></i>'
                    f'{_esc(a["name"])} <strong>{_esc(a["share_display"])}</strong></span>'
                )
            parts_st.append(
                f'<div class="dp-block-title"><span>{"预算金额区间结构" if is_tender else "中标金额区间结构"}</span>'
                f'<span class="dp-block-hint">按金额量级分段</span></div>'
                f'<div class="dp-stack-bar">{"".join(segs)}</div>'
                f'<div class="dp-legend" style="margin-bottom:8px;">{"".join(legs)}</div>'
            )
        if top_areas:
            chips = "".join(
                f'<span class="dp-chip">{_esc(ar["name"])} <strong>{_esc(ar["count_display"])}</strong>'
                f'<span style="opacity:.75;">({_esc(ar["share_display"])})</span></span>'
                for ar in top_areas[:6]
            )
            parts_st.append(
                f'<div class="dp-block-title" style="margin-top:4px;"><span>{"重点招标区域分布" if is_tender else "核心中标区域版图"}（Top {min(6, len(top_areas))}）</span>'
                f'<span class="dp-block-hint">按频次降序</span></div>'
                f'<div class="dp-chips">{chips}</div>'
            )
        struct_html = f'<div class="dp-block">{"".join(parts_st)}</div>'

    # 5. Partners (Top Winners / Top Buyers) + Segment Bar + Agents
    top_partners = detail.get("top_partners") or []
    seg_list = detail.get("partner_segments_list") or []
    top_agents = detail.get("top_agents") or []
    eco_html = ""
    if top_partners or top_agents:
        eco_parts = []
        if seg_list:
            seg_segs = []
            seg_legs = []
            for idx, sg in enumerate(seg_list[:4]):
                col = _SEG_COLORS[idx % len(_SEG_COLORS)]
                seg_segs.append(f'<div style="width:{max(4.0, float(sg["pct"])):.1f}%;background:{col};"></div>')
                seg_legs.append(
                    f'<span class="dp-leg-item"><i class="dp-dot" style="background:{col};"></i>'
                    f'{_esc(sg["segment"])} <strong>{sg["pct"]:.0f}%</strong></span>'
                )
            eco_parts.append(
                f'<div class="dp-block-title"><span>{"合作供应商类型构成" if is_tender else "甲方大客户客群结构"}</span>'
                f'<span class="dp-block-hint">样本 {detail.get("partner_total_distinct", 0)} 家主体</span></div>'
                f'<div class="dp-stack-bar">{"".join(seg_segs)}</div>'
                f'<div class="dp-legend" style="margin-bottom:8px;">{"".join(seg_legs)}</div>'
            )
        if top_partners:
            p_rows = []
            for idx, pr in enumerate(top_partners[:4], start=1):
                rk_cls = "dp-rank dp-rank-1" if idx == 1 else "dp-rank"
                amt_bit = f" · {pr['累计披露金额']}" if pr.get("累计披露金额") not in (None, "", "-") else ""
                p_rows.append(
                    '<div class="dp-bar-item">'
                    f'<span class="{rk_cls}">{idx}</span>'
                    f'<span class="dp-bar-name" title="{_esc(pr["名称"])}">{_esc(pr["名称"])}</span>'
                    f'<div class="dp-track"><div class="{bar_fill_cls}" style="width:{float(pr.get("bar_pct") or 20):.1f}%;"></div></div>'
                    f'<span class="dp-bar-val">{pr["合作次数"]}次{_esc(amt_bit)}</span>'
                    '</div>'
                )
            eco_parts.append(
                f'<div class="dp-block-title"><span>{"高频合作中标方（样本）" if is_tender else "高频大客户甲方（样本）"}</span>'
                f'<span class="dp-block-hint">按合作频次排序</span></div>'
                f'<div class="dp-bar-list">{"".join(p_rows)}</div>'
            )
        if top_agents:
            ag_chips = "".join(f'<span class="dp-chip">{_esc(a["代理机构"])} <strong>{a["合作次数"]}次</strong></span>' for a in top_agents[:3])
            eco_parts.append(
                f'<div style="margin-top:8px;"><div class="dp-block-title"><span>常用招标代理机构</span></div><div class="dp-chips">{ag_chips}</div></div>'
            )
        eco_html = f'<div class="dp-block">{"".join(eco_parts)}</div>'

    # 6. Summary & Commercial Action Callout
    summary_txt = str(profile.get("summary") or "").strip()
    action_txt = str(profile.get("action_takeaway") or "").strip()
    footer_html = (
        f'<div class="dp-callout"><strong>{"招标情况分析" if is_tender else "中标情况分析"}：</strong>{highlight_conclusion_html(summary_txt)}</div>'
        if summary_txt else ""
    ) + (
        f'<div class="dp-action"><strong>{"甲方切入建议" if is_tender else "乙方生态切入建议"}：</strong>{highlight_conclusion_html(action_txt)}</div>'
        if action_txt else ""
    )

    return (
        f'<article class="dp-card {side_cls}">'
        f'<div class="dp-card-head">'
        f'<div class="dp-side-row"><div class="dp-side-title">{_esc(title)}</div>'
        f'<span class="dp-side-badge">{_esc(side_badge)}</span></div>'
        f'<div class="dp-side-sub">{_esc(profile.get("role_positioning") or "-")}</div>'
        f'<div class="dp-tags">{tags_html}</div>'
        f'</div>'
        f'<div class="dp-card-body">{kpis_html}{subj_html}{trend_html}{struct_html}{eco_html}{footer_html}</div>'
        f'</article>'
    )


def render_dual_portrait_html(
    dual_profiles: Mapping[str, Any],
    *,
    variant: str = "radar",
) -> str:
    """Render the complete rich visual Dual Portrait block (Hero balance meter + side-by-side rich cards)."""
    if not isinstance(dual_profiles, Mapping):
        return ""
    t_prof = dual_profiles.get("tender_profile") or {}
    w_prof = dual_profiles.get("win_profile") or {}
    if not t_prof.get("has_data") and not w_prof.get("has_data"):
        return ""

    bal = dual_profiles.get("dual_balance") or {}
    t_tot = int(bal.get("tender_total") or 0)
    w_tot = int(bal.get("win_total") or 0)
    t_pct = float(bal.get("tender_pct") or 0.0)
    w_pct = float(bal.get("win_pct") or 0.0)
    t_basis = str(bal.get("tender_basis") or "统计口径")
    w_basis = str(bal.get("win_basis") or "统计口径")

    balance_html = ""
    if t_tot + w_tot > 0:
        seg_t_w = max(4.0, t_pct) if t_tot > 0 else 0.0
        seg_w_w = max(4.0, w_pct) if w_tot > 0 else 0.0
        if seg_t_w + seg_w_w > 100.0:
            scale = 100.0 / (seg_t_w + seg_w_w)
            seg_t_w *= scale
            seg_w_w *= scale
        balance_html = (
            '<div class="dp-balance">'
            '<div class="dp-bal-head">'
            f'<span class="dp-bal-t">甲方对外招标：{t_tot:,} 项（约 {t_pct:.1f}%）</span>'
            f'<span class="dp-bal-w">乙方对外中标：{w_tot:,} 项（约 {w_pct:.1f}%）</span>'
            '</div>'
            '<div class="dp-bal-bar">'
            f'<div class="dp-bal-seg-t" style="width:{seg_t_w:.1f}%;"></div>'
            f'<div class="dp-bal-seg-w" style="width:{seg_w_w:.1f}%;"></div>'
            '</div>'
            '<div class="dp-bal-foot">'
            f'<span>招标统计依据：{_esc(t_basis)}</span>'
            f'<span>中标统计依据：{_esc(w_basis)}</span>'
            '</div>'
            '</div>'
        )

    tabs_html = (
        '<div class="dp-tabs" role="tablist" aria-label="画像视图切换">'
        '<button type="button" class="dp-tab active" data-dp-mode="both">双视角并排对比</button>'
        '<button type="button" class="dp-tab" data-dp-mode="tender">聚焦招标画像（甲方）</button>'
        '<button type="button" class="dp-tab" data-dp-mode="win">聚焦中标画像（乙方）</button>'
        '</div>'
        if variant == "radar"
        else ""
    )

    hero_html = (
        '<div class="dp-hero">'
        '<div class="dp-hero-top">'
        f'<span class="dp-role-pill">双视角定位：{_esc(dual_profiles.get("dual_role_type") or "-")}</span>'
        f'{tabs_html}'
        '</div>'
        f'<div class="dp-hero-desc">{highlight_conclusion_html(dual_profiles.get("dual_role_summary") or "-")}</div>'
        f'{balance_html}'
        '</div>'
    )

    left_card = _render_portrait_side_card(t_prof, is_tender=True)
    right_card = _render_portrait_side_card(w_prof, is_tender=False)
    grid_id = ' id="dpPortraitGrid"' if variant == "radar" else ""
    return f'<div class="dp-wrap">{hero_html}<div class="dp-grid"{grid_id}>{left_card}{right_card}</div></div>'


def render_dual_portrait_markdown(dual_profiles: Mapping[str, Any]) -> str:
    """Render readable, structured Markdown dual-portrait block with visual Unicode bars."""
    if not isinstance(dual_profiles, Mapping):
        return ""
    t_prof = dual_profiles.get("tender_profile") or {}
    w_prof = dual_profiles.get("win_profile") or {}
    if not t_prof.get("has_data") and not w_prof.get("has_data"):
        return ""

    bal = dual_profiles.get("dual_balance") or {}
    lines: List[str] = [
        f"> **双视角角色定位**：`{dual_profiles.get('dual_role_type', '-')}` — {highlight_conclusion_markdown(dual_profiles.get('dual_role_summary', '-'))}",
    ]
    if int(bal.get("tender_total") or 0) + int(bal.get("win_total") or 0) > 0:
        lines.append(
            f"> **招中标力量对比**：甲方对外招标 `{int(bal.get('tender_total') or 0):,}` 项（约 `{float(bal.get('tender_pct') or 0):.1f}%`）"
            f" ⇄ 乙方对外中标 `{int(bal.get('win_total') or 0):,}` 项（约 `{float(bal.get('win_pct') or 0):.1f}%`）"
        )
    lines.append("")

    def _bar(pct: float) -> str:
        filled = max(1, min(10, int(round(pct / 10.0))))
        return "█" * filled + "░" * (10 - filled)

    for label, prof in (("招标画像（甲方 / 采购方视角）", t_prof), ("中标画像（乙方 / 供应方视角）", w_prof)):
        lines.append(f"#### {label}")
        if not prof.get("has_data"):
            lines.append(f"- {prof.get('summary') or '当前公开统计与明细样本中暂未检索到本侧有效记录。'}")
            lines.append("")
            continue
        if prof.get("tags"):
            lines.append(f"- **画像标签**：{' ｜ '.join(f'`{t}`' for t in prof['tags'][:5])}")
        if prof.get("kpi_tiles"):
            kpi_str = " ｜ ".join(f"**{k['label']}** `{k['value']}`" for k in prof["kpi_tiles"][:4])
            lines.append(f"- **核心概览**：{kpi_str}")
        if prof.get("top_subjects"):
            lines.append("- **核心标的排行**：")
            for idx, it in enumerate(prof["top_subjects"][:5], start=1):
                lines.append(f"  {idx}. `{_bar(float(it.get('bar_pct') or 10))}` **{it['name']}** — {it['count_display']} 项（{it['share_display']}）")
        if prof.get("top_amounts"):
            amt_str = "、".join(f"{a['name']}({a['share_display']})" for a in prof["top_amounts"][:5])
            lines.append(f"- **金额区间分布**：{amt_str}")
        if prof.get("top_areas"):
            area_str = "、".join(f"{a['name']}({a['count_display']}项)" for a in prof["top_areas"][:5])
            lines.append(f"- **区域重心（Top 5）**：{area_str}")
        lines.append(f"- **综合研判**：{highlight_conclusion_markdown(prof.get('summary') or '-')}")
        if prof.get("action_takeaway"):
            lines.append(f"- **商务切入建议**：{highlight_conclusion_markdown(prof['action_takeaway'])}")
        lines.append("")

    return "\n".join(lines).rstrip()
