#!/usr/bin/env python3
"""Multi-scenario analytical models for bidding-skill.

Supports three empirically verified high-value bidding intelligence scenarios
beyond generic opportunity tracking (all 100% single-MCP closed loop):
  1. `compare`    — Multi-competitor bid-win benchmarking & overlapping/exclusive buyer mining
  2. `market`     — Track/region bidding prosperity (12-month real slice), buyer sector & player landscape
  3. `compliance` — Pure bidding-compliance & bid-rigging/risk-bidder forensics view
"""
from __future__ import annotations

import datetime as dt
import math
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from bidding_hygiene import classify_notice_stage, normalize_entity_key, parse_clean_amount_wan
from bidding_visuals import sanitize_scope_copy

# --------------------------------------------------------------------------- #
# Scenario metadata & filename registry
# --------------------------------------------------------------------------- #

SCENARIO_META: Dict[str, Dict[str, str]] = {
    "enterprise": {
        "label": "企业全维标讯与商机分析",
        "html_prefix": "标讯机会决策看板",
        "xlsx_prefix": "招投标商机跟进台账",
        "docx_prefix": "招投标商机与合规取证专报",
        "brief_prefix": "标讯机会速报",
        "cover_tag": "招投标全维分析 · 专项决策报告",
        "report_title_suffix": "标讯机会决策分析",
    },
    "compare": {
        "label": "多竞品中标横向对标",
        "html_prefix": "竞品中标横向对标看板",
        "xlsx_prefix": "竞品中标对标台账",
        "docx_prefix": "竞品中标横向对标专报",
        "brief_prefix": "竞品中标对标速报",
        "cover_tag": "竞品中标对标与客户穿透 · 专项决策报告",
        "report_title_suffix": "竞品中标横向对标分析",
    },
    "market": {
        "label": "细分行业市场景气度与竞争格局",
        "html_prefix": "细分市场招采情况看板",
        "xlsx_prefix": "细分市场招采台账",
        "docx_prefix": "细分市场招采情况专报",
        "brief_prefix": "细分市场招采情况速报",
        "cover_tag": "细分行业招采景气与格局 · 专项决策报告",
        "report_title_suffix": "细分行业招采景气与竞争格局分析",
    },
    "compliance": {
        "label": "招采合规与疑似围串标专项核查",
        "html_prefix": "招采合规与关联核查看板",
        "xlsx_prefix": "招采合规取证核查台账",
        "docx_prefix": "招采合规与疑似围串标专报",
        "brief_prefix": "招采合规核查速报",
        "cover_tag": "招采合规与关联风控初筛 · 专项决策报告",
        "report_title_suffix": "招采合规与关联风险专项核查",
    },
}


def resolve_scenario_mode(payload: Mapping[str, Any]) -> str:
    ds = payload.get("data_source") or {}
    core = payload.get("core_analysis") or {}
    raw = str(ds.get("scenario_mode") or core.get("scenario_mode") or "").strip().lower()
    if raw in SCENARIO_META:
        return raw
    if core.get("competitor_compare"):
        return "compare"
    if core.get("market_landscape"):
        return "market"
    return "enterprise"


def get_scenario_meta(mode: str) -> Dict[str, str]:
    return dict(SCENARIO_META.get(mode, SCENARIO_META["enterprise"]))


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

_AGENCY_RE = re.compile(
    r"(?:招标代理|招标有限|招标咨询|招标公司|项目管理|工程咨询|造价咨询|工程代理|咨询有限|咨询服务"
    r"|招采中心|交易中心|政府采购中心|公共资源交易|拍卖有限|采购代理|招标服务中心|国际招标|机电设备招标)"
)

_AMOUNT_BRACKETS_ORDER = ("10万以下", "10万~50万", "50万~100万", "100万~500万", "500万及以上")

_SHORT_NAME_STRIP = (
    "生物医疗电子股份有限公司",
    "医疗科技股份有限公司",
    "数字技术股份有限公司",
    "技术股份有限公司",
    "科技股份有限公司",
    "股份有限公司",
    "集团有限公司",
    "有限责任公司",
    "有限公司",
)


def short_company_name(name: str) -> str:
    s = str(name or "").strip()
    if len(s) <= 8:
        return s
    # Drop leading province/city prefixes for concise chart legends
    s2 = re.sub(r"^(?:深圳|上海|北京|杭州|浙江|广州|江苏|合肥|成都|武汉|中国)", "", s)
    for suf in _SHORT_NAME_STRIP:
        if s2.endswith(suf) and len(s2) - len(suf) >= 2:
            return s2[: -len(suf)]
    for suf in _SHORT_NAME_STRIP:
        if s.endswith(suf) and len(s) - len(suf) >= 2:
            return s[: -len(suf)]
    return s[:10]


def is_agency_name(name: str) -> bool:
    s = str(name or "").strip()
    if not s:
        return True
    return bool(_AGENCY_RE.search(s))


def _text(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    s = " ".join(str(val).split())
    return s or default


def _float_num(val: Any) -> Optional[float]:
    if val in (None, "", "-"):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).replace(",", "").strip()
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(亿|万)?", s)
    if not m:
        return None
    v = float(m.group(1))
    unit = m.group(2) or ""
    if unit == "亿":
        return v * 10000.0
    if "元" in s and "万" not in s and "亿" not in s and v >= 10000:
        return v / 10000.0
    return v


def _fmt_wan(val: Optional[float]) -> str:
    if val is None or val <= 0:
        return "-"
    if val >= 10000:
        return f"{val / 10000:,.2f} 亿元"
    return f"{val:,.2f} 万元"


def _norm_province(raw: Any) -> str:
    if isinstance(raw, Mapping):
        p = _text(raw.get("province") or raw.get("city"), "")
    else:
        p = _text(raw, "")
    if not p or p == "-":
        return "未披露"
    for suffix in ("维吾尔自治区", "壮族自治区", "回族自治区", "自治区", "特别行政区", "省", "市"):
        if p.endswith(suffix) and len(p) > len(suffix):
            p = p[: -len(suffix)]
            break
    return p


def _extract_org_names(raw: Any) -> List[str]:
    out: List[str] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, Mapping):
                n = _text(item.get("name") or item.get("enterpriseName"), "")
            else:
                n = _text(item, "")
            if n and n != "-" and n not in out:
                out.append(n)
    elif isinstance(raw, str) and raw.strip() and raw.strip() != "-":
        out.append(raw.strip())
    return out


def _classify_buyer_sector(org_list: Any, title: str = "") -> str:
    """Prefer native `oeEnterpriseType.first`, then deterministic org-name classification."""
    names: List[str] = []
    if isinstance(org_list, list):
        for item in org_list:
            if isinstance(item, Mapping):
                n = _text(item.get("name"), "")
                if n:
                    names.append(n)
                oe = item.get("oeEnterpriseType")
                if isinstance(oe, Mapping):
                    firsts = oe.get("first")
                    if isinstance(firsts, list):
                        for f in firsts:
                            fs = _text(f, "")
                            if fs and fs not in ("-", "其他", "未标注"):
                                return fs
    probe = " ".join(names) + " " + str(title or "")
    if any(k in probe for k in ("医院", "卫生院", "妇幼保健", "疾控", "医疗中心", "中医馆", "卫健")):
        return "医疗卫生"
    if any(k in probe for k in ("大学", "学院", "中学", "小学", "学校", "研究院", "研究所", "实验室", "科学院")):
        return "教育单位"
    if any(k in probe for k in ("人民政府", "政府", "公安局", "教育局", "数据局", "财政局", "管理委员会", "指挥部", "监测中心", "信息中心", "大数据中心", "机关")):
        return "政府机关"
    if any(k in probe for k in ("银行", "证券", "保险", "农信", "金融", "基金", "信托")):
        return "金融企业"
    if any(k in probe for k in ("电信", "移动", "联通", "铁塔", "广电")):
        return "通信运营商"
    if any(k in probe for k in ("电网", "电力", "能源", "石化", "石油", "煤炭", "核电", "新能源", "算力", "数据集团", "数字集团", "城投", "建投", "交投", "国投")):
        return "国央企业"
    return "企业及其他"


def _last_12_month_ranges(ref_date: Optional[dt.date] = None) -> List[Tuple[str, str, str]]:
    """Return 12 consecutive (YYYY-MM, start_date, end_date) tuples ending in ref_date's month."""
    today = ref_date or dt.date.today()
    y, m = today.year, today.month
    months: List[Tuple[int, int]] = []
    for _ in range(12):
        months.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months.reverse()
    out: List[Tuple[str, str, str]] = []
    for yr, mo in months:
        start = dt.date(yr, mo, 1)
        if mo == 12:
            nxt = dt.date(yr + 1, 1, 1)
        else:
            nxt = dt.date(yr, mo + 1, 1)
        end = min(today, nxt - dt.timedelta(days=1))
        out.append((f"{yr:04d}-{mo:02d}", start.isoformat(), end.isoformat()))
    return out


# --------------------------------------------------------------------------- #
# Scenario A: Multi-Competitor Bid-Win Comparison Model (`compare`)
# --------------------------------------------------------------------------- #

def source_ratio_percent(value: Any) -> Optional[Decimal]:
    """Parse a compare endpoint percentage already expressed in percentage points."""
    try:
        ratio = Decimal(str(value).strip().removesuffix("%"))
    except InvalidOperation:
        return None
    return ratio if ratio.is_finite() and 0 <= ratio <= 100 else None


def format_source_ratio(value: Any) -> str:
    ratio = source_ratio_percent(value)
    if ratio is None:
        return "-"
    if ratio == 0:
        return "0%"
    if isinstance(value, str) and value.strip().endswith("%"):
        return value.strip()
    return f"{ratio:f}%"


def _compare_notice_role(item: Mapping[str, Any], company: str) -> str:
    role = _text(item.get("role"), "")
    info_type = _text(item.get("infoType") or item.get("biddingInfoType"), "")
    title = _text(item.get("title") or item.get("biddingAnncTitle"), "")
    stage = classify_notice_stage(info_type, title)
    if stage == "变更/更正/流标" or item.get("_is_corrective"):
        return ""
    if role in {"招标", "采购", "招标方", "采购方", "招标代理"}:
        return ""
    if "候选" in f"{role} {info_type} {title}" or "评标结果" in info_type + title:
        return "中标候选"
    winners = _extract_org_names(item.get("biddingWinningInfoList") or item.get("winningBidderList"))
    if winners:
        return "中标" if normalize_entity_key(company) in {normalize_entity_key(x) for x in winners} else ""
    if role in {"中标", "成交", "中标方", "成交方", "中标人", "成交人"}:
        return "中标"
    return ""


def _compare_amount(item: Mapping[str, Any]) -> Optional[float]:
    for key in ("biddingWinningVolume", "projectAmount", "biddingProjectAmount"):
        if key != "biddingWinningVolume" and item.get("_amount_anomaly"):
            continue
        amount, _ = parse_clean_amount_wan(item.get(key))
        if amount is not None and amount > 0 and math.isfinite(amount):
            return amount
    return None


def build_competitor_compare_model(
    competitor_inputs: Sequence[Mapping[str, Any]],
    *,
    hygiene_audits: Optional[Sequence[Mapping[str, Any]]] = None,
    dry_run: bool = False,
    as_of: Optional[dt.date] = None,
    archived_ledger: bool = False,
) -> Dict[str, Any]:
    """Build structured multi-competitor bid-win benchmarking & buyer-overlap model."""
    as_of = as_of or dt.date.today()
    comp_summaries: List[Dict[str, Any]] = []
    all_years: set[str] = set()
    province_totals: Dict[str, int] = {}
    buyer_matrix: Dict[str, Dict[str, Dict[str, Any]]] = {}  # buyer -> comp_name -> stats
    recent_ledger: List[Dict[str, Any]] = []
    agency_filtered_total = 0
    buyer_display_names: Dict[str, str] = {}

    short_counts = Counter(short_company_name(_text(ci.get("name"))) for ci in competitor_inputs)
    for ci in competitor_inputs:
        name = _text(ci.get("name"))
        sname = short_company_name(name)
        if short_counts[sname] > 1:
            sname = name
        ws = ci.get("win_stats") if isinstance(ci.get("win_stats"), Mapping) else {}
        base = ci.get("base_info") if isinstance(ci.get("base_info"), Mapping) else {}
        base_inner = base.get("base_info") if isinstance(base.get("base_info"), Mapping) else base
        raw_items = [x for x in (ci.get("raw_items") or []) if isinstance(x, Mapping)]

        # 1. Full historical yearly trend from win_stats
        trend_map: Dict[str, int] = {}
        for row in (ws.get("winbidTrend") or []):
            if isinstance(row, Mapping) and row.get("year"):
                yr = str(row["year"]).strip()
                count = _float_num(row.get("count"))
                if yr.isdecimal() and len(yr) == 4 and int(yr) <= as_of.year and count is not None and math.isfinite(count) and count >= 0:
                    trend_map[yr] = int(count)
                    all_years.add(yr)
        hist_total = sum(trend_map.values()) if trend_map else None

        # An omitted amount bracket remains unknown.
        amt_map = dict.fromkeys(_AMOUNT_BRACKETS_ORDER)
        amt_cnt_map = dict.fromkeys(_AMOUNT_BRACKETS_ORDER)
        amt_display_map = dict.fromkeys(_AMOUNT_BRACKETS_ORDER, "-")
        for row in (ws.get("winbidAmountStatList") or []):
            if isinstance(row, Mapping) and row.get("range") in amt_map:
                rg = str(row["range"])
                percent = source_ratio_percent(row.get("percent"))
                amt_map[rg] = float(percent) if percent is not None else None
                amt_display_map[rg] = format_source_ratio(row.get("percent"))
                amt_cnt_map[rg] = row.get("count")
        large_500w_pct = amt_map["500万及以上"]
        mid_pct = amt_map["100万~500万"]
        counts = list(amt_cnt_map.values())
        # Compute on original counts whenever every bracket is available, including zeros.
        if all(re.fullmatch(r"[0-9]+", str(value).strip()) for value in counts):
            numeric_counts = [int(value) for value in counts]
            denominator = sum(numeric_counts)
            large_100w_pct = sum(numeric_counts[-2:]) / denominator * 100 if denominator else None
        elif mid_pct is not None and large_500w_pct is not None:
            large_100w_pct = mid_pct + large_500w_pct
        else:
            large_100w_pct = None

        # 3. Full historical provinces
        prov_map: Dict[str, int] = {}
        for row in (ws.get("winbidAreaStat") or []):
            if isinstance(row, Mapping) and row.get("area"):
                pr = _norm_province(row["area"])
                count = _float_num(row.get("count"))
                if pr and pr != "未披露" and count is not None and math.isfinite(count) and count >= 0:
                    cnt = int(count)
                    prov_map[pr] = prov_map.get(pr, 0) + cnt
                    province_totals[pr] = province_totals.get(pr, 0) + cnt
        top_provs = sorted(prov_map.items(), key=lambda kv: (-kv[1], kv[0]))

        # 4. Core subjects
        subjects: List[Dict[str, Any]] = []
        for row in (ws.get("winbidStatList") or [])[:10]:
            if isinstance(row, Mapping) and row.get("subjectMatter"):
                ratio = source_ratio_percent(row.get("percent"))
                subjects.append({
                    "subject": _text(row.get("subjectMatter")),
                    "count": row.get("count"),
                    "percent": float(ratio) if ratio is not None else None,
                    "percent_display": format_source_ratio(row.get("percent")),
                })

        # 5. Terminal buyer extraction from multi-page bidding_info (excluding agencies)
        win_rows_cnt = 0
        cand_rows_cnt = 0
        disclosed_amt_sum = 0.0
        disclosed_amt_n = 0
        comp_terminal_buyers: Dict[str, Dict[str, Any]] = {}
        for item in raw_items:
            role = _compare_notice_role(item, name)
            if not role:
                continue
            confirmed = role == "中标"
            if confirmed:
                win_rows_cnt += 1
            else:
                cand_rows_cnt += 1
            amt = _compare_amount(item) if confirmed else None
            if amt is not None and amt > 0:
                disclosed_amt_sum += amt
                disclosed_amt_n += 1
            pdate = _text(item.get("publishDate") or item.get("biddingPublishTime"))[:10]
            reg = _norm_province(item.get("projectRegion") or item.get("biddingRegion"))
            raw_subjects = item.get("subjectMatterList") or item.get("biddingSubjectMatter") or []
            if isinstance(raw_subjects, str):
                raw_subjects = [raw_subjects]
            subjs = [str(s).strip() for s in raw_subjects if str(s).strip()]
            subj_str = "、".join(subjs[:3]) or "-"
            title = _text(item.get("title") or item.get("biddingAnncTitle"))

            raw_buyers = (
                _extract_org_names(item.get("purchasingBidderList"))
                or _extract_org_names(item.get("biddingPurchasingInfoList"))
            )
            term_buyers: List[str] = []
            seen_keys: set[str] = set()
            for bn in raw_buyers if confirmed else []:
                buyer_key = normalize_entity_key(bn)
                if not buyer_key or buyer_key in seen_keys or buyer_key == normalize_entity_key(name):
                    continue
                seen_keys.add(buyer_key)
                if is_agency_name(bn):
                    agency_filtered_total += 1
                    continue
                bn = buyer_display_names.setdefault(buyer_key, bn)
                term_buyers.append(bn)
                bt = comp_terminal_buyers.setdefault(
                    bn, {"wins": 0, "amount_wan": 0.0, "latest_date": "", "subjects": [], "region": reg}
                )
                bt["wins"] += 1
                if amt is not None and amt > 0:
                    bt["amount_wan"] += amt
                if pdate > bt["latest_date"]:
                    bt["latest_date"] = pdate
                if subj_str != "-" and subj_str not in bt["subjects"] and len(bt["subjects"]) < 3:
                    bt["subjects"].append(subj_str)

                bm = buyer_matrix.setdefault(bn, {})
                bmc = bm.setdefault(name, {"wins": 0, "amount_wan": 0.0, "latest_date": "", "subjects": [], "region": reg})
                bmc["wins"] += 1
                if amt is not None and amt > 0:
                    bmc["amount_wan"] += amt
                if pdate > bmc["latest_date"]:
                    bmc["latest_date"] = pdate
                if subj_str != "-" and subj_str not in bmc["subjects"] and len(bmc["subjects"]) < 2:
                    bmc["subjects"].append(subj_str)

            recent_ledger.append({
                "competitor": sname,
                "competitor_full": name,
                "publish_date": pdate,
                "role": role,
                "title": title,
                "buyer": "、".join(term_buyers) if term_buyers else ("、".join(raw_buyers) if raw_buyers else "-"),
                "region": reg,
                "amount_wan": amt,
                "amount_display": _fmt_wan(amt),
                "subject": subj_str,
            })

        complete_years = sorted(y for y in trend_map if int(y) < as_of.year)
        yoy_pct = None
        yoy_label = "-"
        if len(complete_years) >= 2:
            prior_year, latest_year = complete_years[-2:]
            prior, latest = trend_map[prior_year], trend_map[latest_year]
            if int(latest_year) - int(prior_year) == 1 and prior > 0:
                yoy_pct = (latest - prior) / prior * 100.0
                yoy_label = f"{yoy_pct:+.2f}%（{latest_year} vs {prior_year}）"

        reg_cap = _text(base_inner.get("regCapital") or base_inner.get("regCapitalValue"))
        found_time = _text(base_inner.get("foundTime"))[:10] if base_inner.get("foundTime") else "-"

        comp_summaries.append({
            "name": name,
            "short_name": sname,
            "found_time": found_time,
            "reg_capital": reg_cap,
            "hist_total_wins": hist_total,
            "wins_2024": trend_map.get("2024"),
            "wins_2025": trend_map.get("2025"),
            "wins_2026": trend_map.get("2026"),
            "yoy_pct": yoy_pct,
            "yoy_label": yoy_label,
            "large_100w_pct": large_100w_pct,
            "large_500w_pct": large_500w_pct,
            "amount_brackets": amt_map,
            "amount_bracket_display": amt_display_map,
            "amount_counts": amt_cnt_map,
            "province_count": len(prov_map),
            "province_map": prov_map,
            "top_provinces_display": "、".join(f"{p}({c})" for p, c in top_provs[:4]) or "-",
            "top_subjects": subjects,
            "top_subjects_display": "、".join(
                x["subject"] + (f"（{x['percent_display']}）" if x["percent"] is not None else "")
                for x in subjects[:4]
            ) or "-",
            "trend_map": trend_map,
            "sample_total_fetched": len(raw_items),
            "sample_upstream_total": ci.get("bidding_total"),
            "sample_win_rows": win_rows_cnt,
            "sample_candidate_rows": cand_rows_cnt,
            "unique_terminal_buyers": len(comp_terminal_buyers),
            "disclosed_amt_sum_wan": round(disclosed_amt_sum, 2),
            "disclosed_amt_display": _fmt_wan(disclosed_amt_sum),
            "disclosed_amt_count": disclosed_amt_n,
            "_terminal_buyers": comp_terminal_buyers,
        })

    # Shared Year Axis (last 7 years up to latest year)
    shared_years = sorted(all_years)[-7:]
    yearly_series = [
        {"name": c["short_name"], "data": [c["trend_map"].get(y) for y in shared_years]}
        for c in comp_summaries
    ]

    # Combined Top 10 Provinces
    top10_provs = [p for p, _ in sorted(province_totals.items(), key=lambda kv: (-kv[1], kv[0]))[:10]]
    province_series = [
        {"name": c["short_name"], "data": [c["province_map"].get(p, 0) if c["province_map"] else None for p in top10_provs]}
        for c in comp_summaries
    ]

    # Amount brackets comparison
    amount_series = [
        {"name": c["short_name"], "data": [c["amount_brackets"].get(b, 0.0) for b in _AMOUNT_BRACKETS_ORDER]}
        for c in comp_summaries
    ]

    # Overlapping terminal buyers (>=2 competitors won) & Exclusive Strongholds
    overlapping_buyers: List[Dict[str, Any]] = []
    for bname, per_comp in buyer_matrix.items():
        if len(per_comp) >= 2:
            tot_w = sum(v["wins"] for v in per_comp.values())
            latest = max(v["latest_date"] for v in per_comp.values())
            reg = next((v["region"] for v in per_comp.values() if v["region"] != "未披露"), "未披露")
            breakdown = {
                c["short_name"]: per_comp.get(c["name"], {}).get("wins", 0)
                for c in comp_summaries
            }
            subjs_all: List[str] = []
            for v in per_comp.values():
                for s in v["subjects"]:
                    if s not in subjs_all:
                        subjs_all.append(s)
            overlapping_buyers.append({
                "buyer": bname,
                "region": reg,
                "total_wins": tot_w,
                "competitors_matched": len(per_comp),
                "breakdown": breakdown,
                "breakdown_display": " ｜ ".join(f"{k}: {v}次" for k, v in breakdown.items()),
                "latest_date": latest or "-",
                "subjects": "；".join(subjs_all[:3]) or "-",
            })
    overlapping_buyers.sort(key=lambda x: (-x["competitors_matched"], -x["total_wins"], x["buyer"]))

    exclusive_buyers: List[Dict[str, Any]] = []
    for c in comp_summaries:
        tb = c.pop("_terminal_buyers", {})
        excl_rows = []
        for bname, st in tb.items():
            if len(buyer_matrix.get(bname, {})) == 1:
                excl_rows.append((bname, st))
        excl_rows.sort(key=lambda kv: (-kv[1]["wins"], -kv[1]["amount_wan"], kv[0]))
        for bname, st in excl_rows:
            exclusive_buyers.append({
                "owner": c["short_name"],
                "owner_full": c["name"],
                "buyer": bname,
                "region": st["region"],
                "win_count": st["wins"],
                "amount_display": _fmt_wan(st["amount_wan"]),
                "latest_date": st["latest_date"] or "-",
                "subjects": "；".join(st["subjects"][:2]) or "-",
            })

    # Compare the same complete years and dimensions across all peers.
    common_complete = [
        y for y in shared_years if int(y) < as_of.year and all(y in c["trend_map"] for c in comp_summaries)
    ][-2:]
    radar_rows = [
        [c["hist_total_wins"],
         sum(c["trend_map"][y] for y in common_complete) if len(common_complete) == 2 else None,
         c["large_100w_pct"],
         c["province_count"] if c["province_map"] else None,
         c["unique_terminal_buyers"] if c["sample_win_rows"] else None]
        for c in comp_summaries
    ]
    radar_indicators = [
        {"name": "历史中标体量", "max": 100},
        {"name": "近两完整年度中标", "max": 100},
        {"name": "百万级大单占比", "max": 100},
        {"name": "省域覆盖", "max": 100},
        {"name": "样本终端甲方", "max": 100},
    ]
    radar_series = []
    if radar_rows and all(value is not None for row in radar_rows for value in row):
        maxima = [max(axis) or 1 for axis in zip(*radar_rows)]
        radar_series = [
            {"name": c["short_name"], "value": [round(v / m * 100, 1) for v, m in zip(row, maxima)]}
            for c, row in zip(comp_summaries, radar_rows)
        ]

    recent_ledger.sort(key=lambda r: (r["publish_date"], r["amount_wan"] or 0.0), reverse=True)
    exec_cards: List[Dict[str, str]] = []
    with_history = [c for c in comp_summaries if c["trend_map"]]
    if with_history:
        history_body = "；".join(
            f"{c['short_name']}在已列年度累计中标 {c['hist_total_wins']:,} 次"
            + (f"，最新可比年度同比 {c['yoy_label']}" if c["yoy_pct"] is not None else "")
            for c in with_history
        )
        changed = [c for c in with_history if c["yoy_pct"] is not None]
        if changed and any(c["yoy_pct"] != 0 for c in changed):
            trend = max(changed, key=lambda c: abs(c["yoy_pct"]))
            trend_title = (
                f"{trend['short_name']}中标次数同比"
                f"{'增长' if trend['yoy_pct'] > 0 else '下降'} {abs(trend['yoy_pct']):.2f}%"
            )
        else:
            trend_title = "已公布年度的中标次数"
        if changed:
            up = sum(c["yoy_pct"] > 0 for c in changed)
            down = sum(c["yoy_pct"] < 0 for c in changed)
            trend_reading = f"{len(changed)} 家具备可比年度，录得增长 {up} 家、下降 {down} 家、持平 {len(changed) - up - down} 家"
        else:
            trend_reading = "公开统计已列示各企业历史中标次数，当前年度覆盖不足以做同比比较"
        exec_cards.append({
            "tone": "info", "tag": "中标走势", "title": trend_title,
            "body": history_body + "。", "conclusion": trend_reading,
        })

    with_amount = [c for c in comp_summaries if c["large_100w_pct"] is not None]
    if with_amount:
        amount_body = "；".join(f"{c['short_name']}约 {c['large_100w_pct']:.2f}%" for c in with_amount)
        amount_conclusion = "已有可核对的项目金额构成，须使用相同的金额分档比较各家项目组合"
        if len(with_amount) >= 2:
            highest = max(c["large_100w_pct"] for c in with_amount)
            lowest = min(c["large_100w_pct"] for c in with_amount)
            difference = highest - lowest
            amount_conclusion = (
                f"在 {len(with_amount)} 家披露企业中，最高与最低的百万级项目占比相差约 {difference:.2f} 个百分点"
                if difference else "已披露企业的百万级项目占比相同，金额构成可继续按各档对照"
            )
        exec_cards.append({
            "tone": "info", "tag": "项目金额", "title": "百万级项目占比",
            "body": f"按已公布的金额分档推算，100 万元及以上项目的占比为{amount_body}。",
            "conclusion": amount_conclusion,
        })

    if buyer_matrix:
        overlap = len(overlapping_buyers)
        names = "、".join(row["buyer"] for row in overlapping_buyers[:4])
        exec_cards.append({
            "tone": "warn" if overlap else "accent", "tag": "样本终端甲方",
            "title": f"{overlap} 家采购单位有多家企业中标" if overlap else "样本中未观察到共同采购单位",
            "body": f"确认中标样本中识别出 {len(buyer_matrix)} 家去重终端甲方，"
                    f"其中 {overlap} 家重合，约占 {overlap / len(buyer_matrix):.2%}。"
                    + (f"代表单位包括{names}。" if names else ""),
            "conclusion": (
                "重合单位已有多家对标企业的中标记录，可按公告日期和项目标的进一步核对"
                if overlap else "留存的确认中标明细中暂未观察到多家对标企业在同一采购单位中标"
            ),
        })

    with_regions = [c for c in comp_summaries if c["province_map"]]
    if with_regions:
        region_body = "；".join(
            f"{c['short_name']}覆盖 {c['province_count']} 个省级地区，频次较高的地区为{c['top_provinces_display']}"
            for c in with_regions
        )
        regions = [c["top_provinces_display"].split("、", 1)[0].split("(", 1)[0] for c in with_regions]
        unique_regions = list(dict.fromkeys(regions))
        exec_cards.append({
            "tone": "info", "tag": "区域格局", "title": "已披露省域覆盖", "body": region_body + "。",
            "conclusion": f"各企业披露中标次数最高的地区包括{'、'.join(unique_regions)}，可按该地区核对各企业中标次数",
        })

    # Hygiene summary
    observed_rows = sum(c["sample_total_fetched"] for c in comp_summaries)
    raw_tot = sum(int(a.get("raw_count") or 0) for a in hygiene_audits) if hygiene_audits else observed_rows
    clean_tot = sum(int(a.get("clean_count") or 0) for a in hygiene_audits) if hygiene_audits else observed_rows
    dedup_tot = sum(int(a.get("dedup_removed") or 0) for a in (hygiene_audits or []))
    findings_actions = [
        {
            "问题类型": "招标代理机构过滤与终端甲方提纯",
            "发现情况": f"在多竞品近期中标明细中识别出 {agency_filtered_total} 次采购方字段登记为招标代理/项目管理机构而非最终甲方。",
            "处理方式": "以已确认中标公告的采购单位字段识别终端甲方，排除可辨识的招标代理机构，按规范化单位名称去重。",
        },
        {
            "问题类型": "多竞品跨平台公告去重与主体归一化",
            "发现情况": f"共核查 {len(comp_summaries)} 家竞品原始标讯 {raw_tot} 条，去重剔除 {dedup_tot} 条，保留有效明细 {clean_tot} 条。",
            "处理方式": "按企业分别整理历史统计与明细样本，候选公告单独列记，仅确认中标明细进入公告金额和甲方重合统计。",
        },
    ]
    hygiene = {
        "raw_records": raw_tot,
        "clean_records": clean_tot,
        "dedup_removed": dedup_tot,
        "agency_filtered": agency_filtered_total,
        "findings_and_actions": findings_actions,
        "summary_text": f"共核查 {len(comp_summaries)} 家竞品近期标讯 {raw_tot} 条（清洗后有效 {clean_tot} 条，去重 {dedup_tot} 条），并剔除 {agency_filtered_total} 次招标代理机构干扰以精准识别终端重合甲方。",
    }

    names_joined = " vs ".join(c["short_name"] for c in comp_summaries)
    full_joined = "、".join(c["name"] for c in comp_summaries)
    sample_source = "存档公告明细" if archived_ledger else "分页采集明细"
    sample_desc = "；".join(f"{c['short_name']} {c['sample_total_fetched']} 条" for c in comp_summaries)
    cmp_attn_points = [
        "历史统计采用已返回年度和维度。报告编制当年的记录按已披露进度列示，年度同比采用连续完整年度。",
        "明细金额与终端甲方只统计确认中标公告。中标候选单独保留，识别出的招标代理机构从终端采购单位统计中剔除。",
        "甲方重合率以样本中全部对标企业的去重终端甲方为分母。样本单方中标表示留存明细仅观察到一家对标企业中标。",
        "百万级占比由公开金额分档推算。相对得分以同组各维度最高值为基准。",
    ]
    if archived_ledger:
        cmp_attn_points.append("本次按存档台账可核对的记录重新统计明细。原采集样本含未保留至台账的记录。")
    caliber_formal = {
        "data_scope": f"对标主体为{full_joined}。历史趋势、金额档位、区域与标的来自公开中标聚合；"
                      f"公告披露金额和终端甲方来自{sample_source}（{sample_desc}）。",
        "reference_basis": "公开招投标中标统计、公告明细及工商登记主体信息。",
        "attention_points": cmp_attn_points,
        "attention_text": " ".join(f"{i}. {point}" for i, point in enumerate(cmp_attn_points, start=1)),
    }

    charts = {}
    if shared_years:
        axis_labels = [f"{y}（已披露）" if int(y) == as_of.year else y for y in shared_years]
        charts["yearly_line"] = {"type": "line", "x": axis_labels, "series": yearly_series, "area": False}
    if any(any(value is not None for value in s["data"]) for s in amount_series):
        charts["amount_bar"] = {"type": "bar", "names": list(_AMOUNT_BRACKETS_ORDER), "series": amount_series, "unit": "%"}
    if top10_provs:
        charts["province_bar"] = {"type": "bar", "names": top10_provs, "series": province_series}
    if radar_series and not archived_ledger:
        charts["radar"] = {"type": "radar", "indicators": radar_indicators, "series": radar_series}

    return {
        "evidence_version": 1,
        "sample_source": sample_source,
        "as_of_year": as_of.year,
        "subject_name": names_joined,
        "full_names": [c["name"] for c in comp_summaries],
        "competitors": comp_summaries,
        "shared_years": shared_years,
        "top10_provinces": top10_provs,
        "overlapping_buyers": overlapping_buyers,
        "exclusive_buyers": exclusive_buyers,
        "recent_ledger": recent_ledger,
        "kpis": {
            "competitor_count": len(comp_summaries),
            "combined_hist_wins": sum(c["hist_total_wins"] or 0 for c in comp_summaries) if with_history else None,
            "total_sample_wins": sum(c["sample_win_rows"] for c in comp_summaries),
            "overlap_buyer_count": len(overlapping_buyers),
            "unique_buyers_total": len(buyer_matrix),
            "total_sample_candidates": sum(c["sample_candidate_rows"] for c in comp_summaries),
            "overlap_buyer_ratio": len(overlapping_buyers) / len(buyer_matrix) if buyer_matrix else None,
            "exclusive_count": len(exclusive_buyers),
            "agency_filtered": agency_filtered_total,
        },
        "executive_highlights": exec_cards,
        "charts": charts,
        "data_hygiene": hygiene,
        "caliber_formal": caliber_formal,
        "dry_run": dry_run,
    }


def compare_report_metrics(model: Mapping[str, Any]) -> List[Dict[str, str]]:
    kpis = model["kpis"]
    history = kpis["combined_hist_wins"]
    scope = "存档确认中标" if model.get("archived_collection_coverage") else "分页采集确认中标"
    return [
        {"label": "对标竞品数", "value": f"{kpis['competitor_count']} 家", "hint": "参与横向对标的企业主体"},
        {"label": "历史累计中标合计", "value": f"{history:,} 次" if history is not None else "-",
         "hint": "各竞品已列历史年度统计相加"},
        {"label": "确认中标样本", "value": f"{kpis['total_sample_wins']:,} 条", "hint": scope},
        {"label": "重合终端甲方", "value": f"{kpis['overlap_buyer_count']} 家",
         "hint": "确认中标样本中两家及以上对标企业分别中标的采购单位"},
        {"label": "覆盖终端甲方合计", "value": f"{kpis['unique_buyers_total']} 家",
         "hint": "确认中标样本中所有对标企业的终端采购单位跨企业去重"},
    ]


def build_compare_data_insights(payload: Mapping[str, Any]) -> List[Dict[str, str]]:
    model = (payload.get("core_analysis") or {}).get("competitor_compare") or {}
    items = []
    for card in model.get("executive_highlights") or []:
        conclusion = card.get("conclusion")
        if conclusion:
            evidence = card["body"].rstrip("。").replace("。代表单位", "，代表单位")
            items.append({
                "topic": card["title"], "tag": card["tag"], "tone": card["tone"],
                "evidence": evidence, "conclusion": conclusion,
                "sentence": f"{evidence}。{conclusion.rstrip('。')}。",
            })
    if not model or len(items) >= 3:
        return items

    peers = model["competitors"]
    coverage_rows = [
        (
            "年度统计可比范围", "年度范围",
            f"{len(peers)} 家对标企业中，有 {sum(bool(p['trend_map']) for p in peers)} 家具备分年中标记录",
            "规模与走势只在已披露年度内比较，完整年度和当年已披露数据分别列示",
        ),
        (
            "百万级项目金额可比范围", "金额口径",
            f"{len(peers)} 家对标企业中，有 {sum(p['large_100w_pct'] is not None for p in peers)} 家具备两档百万级金额占比",
            "优先按公开金额各档原始次数计算，缺少完整次数时按已披露的两档占比估算",
        ),
        (
            "终端甲方重合的样本范围", "终端样本",
            f"明细中有 {model['kpis']['total_sample_wins']} 条确认中标和 {model['kpis']['unique_buyers_total']} 家可识别终端甲方",
            "客户重合以确认中标公告中的去重采购单位计量，证据范围限于当前明细",
        ),
    ]
    for topic, tag, evidence, conclusion in coverage_rows:
        items.append({
            "topic": topic, "tag": tag, "tone": "info", "evidence": evidence, "conclusion": conclusion,
            "sentence": f"{evidence}。{conclusion.rstrip('。')}。",
        })
        if len(items) == 3:
            break
    return items


def rebuild_archived_compare_model(model: Mapping[str, Any], generated_at: Any) -> Dict[str, Any]:
    """Recover the evidence that remains reviewable in a legacy announcement ledger."""
    try:
        as_of = dt.date.fromisoformat(str(generated_at)[:10])
    except ValueError:
        as_of = None

    ledger = model.get("recent_ledger") or []
    per_company: Dict[str, List[Dict[str, Any]]] = {}
    uncertain = []
    for row in ledger:
        name = row.get("competitor_full")
        if not name:
            continue
        title = _text(row.get("title"), "")
        role = row.get("role")
        result_title = classify_notice_stage("", title) == "中标/成交结果" or re.search(
            r"(?:中标|成交)[)）]?\s*(?:结果|公告)", title
        )
        is_corrective = classify_notice_stage("", title) == "变更/更正/流标"
        if is_corrective:
            uncertain.append({**row, "role": "更正或终止", "amount_wan": None, "amount_display": "-"})
            continue
        if role == "中标" and not result_title and "候选" not in title and "评标结果" not in title:
            uncertain.append({**row, "role": "待核验", "amount_wan": None, "amount_display": "-"})
            continue
        per_company.setdefault(name, []).append({
            "role": role, "title": title, "publishDate": row.get("publish_date"),
            "purchasingBidderList": str(row.get("buyer") or "").split("、"),
            "projectRegion": row.get("region"), "biddingWinningVolume": row.get("amount_wan"),
            "subjectMatterList": [row["subject"]] if row.get("subject") not in (None, "-") else [],
        })

    peer_inputs = []
    original_coverage = []
    for peer in model.get("competitors") or []:
        name = peer["name"]
        peer_inputs.append({
            "name": name, "base_info": {"regCapital": peer.get("reg_capital"), "foundTime": peer.get("found_time")},
            "raw_items": per_company.get(name, []),
            "win_stats": {
                "winbidTrend": [{"year": y, "count": n} for y, n in (peer.get("trend_map") or {}).items()],
                "winbidAmountStatList": [
                    {"range": bracket, "percent": ratio, "count": (peer.get("amount_counts") or {}).get(bracket)}
                    for bracket, ratio in (peer.get("amount_brackets") or {}).items()
                    if ratio is not None or (peer.get("amount_counts") or {}).get(bracket) is not None
                ],
                "winbidAreaStat": [{"area": area, "count": n} for area, n in (peer.get("province_map") or {}).items()],
                "winbidStatList": [
                    {"subjectMatter": item.get("subject"), "count": item.get("count"), "percent": item.get("percent")}
                    for item in peer.get("top_subjects") or []
                ],
            },
        })
        original_coverage.append({
            "name": name, "collected_rows": peer.get("sample_total_fetched"),
            "published_total": peer.get("sample_upstream_total"),
        })

    rebuilt = build_competitor_compare_model(peer_inputs, as_of=as_of, archived_ledger=True, dry_run=bool(model.get("dry_run")))
    rebuilt["archived_collection_coverage"] = {
        "peers": original_coverage, "archived_ledger_rows": len(ledger),
        "uncertain_ledger_rows": sum(row["role"] == "待核验" for row in uncertain),
        "corrective_ledger_rows": sum(row["role"] == "更正或终止" for row in uncertain),
    }
    rebuilt["recent_ledger"] = sorted(
        [*rebuilt["recent_ledger"], *uncertain], key=lambda row: row.get("publish_date") or "", reverse=True
    )
    caliber = rebuilt["caliber_formal"]
    coverage = rebuilt["archived_collection_coverage"]
    kpis = rebuilt["kpis"]
    peers = rebuilt["competitors"]
    per_peer = "、".join(f"{p['short_name']} {p['sample_win_rows']} 条" for p in peers)
    retained = (
        f"存档台账 {len(ledger)} 条中，确认中标 {kpis['total_sample_wins']} 条（{per_peer}），"
        f"另有候选 {kpis['total_sample_candidates']} 条、待核验 {coverage['uncertain_ledger_rows']} 条、"
        f"更正或终止 {coverage['corrective_ledger_rows']} 条。"
    )
    caliber["data_scope"] = (
        "历史趋势、金额档位、区域与标的采用公开中标统计。" + retained
        + "客户重合与公告金额仅按确认中标的明细计算。"
    )
    rebuilt["sample_source"] = f"存档公告 {len(ledger)} 条，其中 {kpis['total_sample_wins']} 条符合中标核对条件"
    hygiene = rebuilt["data_hygiene"]
    hygiene.update(raw_records=len(ledger), clean_records=kpis["total_sample_wins"], summary_text=retained)
    for finding in hygiene.get("findings_and_actions", []):
        if "去重与主体" in finding.get("问题类型", ""):
            finding["发现情况"] = retained
    caliber["attention_points"].append(
        "旧台账未保留原始角色和中标企业字段。以台账角色与明确结果类标题交叉核对，标题无法确认的记录列为待核验。旧台账未区分金额字段类型，列示为公告披露金额。"
    )
    caliber["attention_text"] = " ".join(
        f"{i}. {point}" for i, point in enumerate(caliber["attention_points"], start=1)
    )
    return rebuilt


# --------------------------------------------------------------------------- #
# Scenario B: Market Track Prosperity & Competitive Landscape Model (`market`)
# --------------------------------------------------------------------------- #

def market_monthly_count_copy(kpis: Mapping[str, Any]) -> Tuple[str, str]:
    total = kpis.get("total_12m")
    if total is None:
        observed = kpis.get("months_with_count", 0)
        return "待补齐", f"已取得 {observed} / 12 个月的计数"
    peak = kpis.get("peak_count")
    hint = f"峰值月 {kpis.get('peak_month', '-')}（{peak:,} 条）" if peak is not None else "已取得完整月份计数"
    return f"{total:,} 条", hint


def build_market_landscape_model(
    *,
    keyword: str,
    region_label: str = "全国",
    monthly_slices: Sequence[Mapping[str, Any]],
    amount_buckets: Sequence[Mapping[str, Any]],
    cleaned_items: Sequence[Mapping[str, Any]],
    upstream_total: Optional[int] = None,
    detail_enriched_count: int = 0,
    hygiene_audits: Optional[Sequence[Mapping[str, Any]]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Build market track prosperity, buyer structure, price band & winning-player landscape."""
    months = []
    for item in monthly_slices:
        count = item.get("count")
        months.append({"month": str(item.get("month")), "count": count if type(count) is int and count >= 0 else None})
    observed_months = [m for m in months if m["count"] is not None]
    complete_months = len(months) == len(observed_months) == 12 and len({m["month"] for m in months}) == 12
    total_12m = sum(m["count"] for m in observed_months) if complete_months else None
    peak_m = max(observed_months, key=lambda x: x["count"]) if complete_months else {"month": "-", "count": None}
    monthly_stats = {"total_12m": total_12m, "peak_month": peak_m["month"], "peak_count": peak_m["count"],
                     "months_with_count": len(observed_months)}
    total_copy, monthly_hint = market_monthly_count_copy(monthly_stats)

    # H2 (recent 6m) vs H1 (prev 6m) prosperity momentum
    if complete_months:
        prev6 = sum(m["count"] for m in months[:6])
        curr6 = sum(m["count"] for m in months[6:])
        half_growth_pct = round((curr6 - prev6) / prev6 * 100.0, 2) if prev6 > 0 else None
    else:
        prev6 = curr6 = 0
        half_growth_pct = None

    # Amount buckets (real upstream total counts per Min/MaxAmount range)
    amt_rows: List[Dict[str, Any]] = []
    amt_sum_all = sum(int(b.get("count") or 0) for b in amount_buckets)
    for b in amount_buckets:
        c = int(b.get("count") or 0)
        pct = round(c / amt_sum_all * 100.0, 2) if amt_sum_all > 0 else 0.0
        amt_rows.append({
            "range": str(b.get("range") or "-"),
            "count": c,
            "share_pct": pct,
            "share_display": f"约 {pct:.2f}%（推算）" if amt_sum_all > 0 else "-",
        })
    large_500w_cnt = sum(r["count"] for r in amt_rows if r["range"] in ("500万~2000万", "2000万以上"))
    large_500w_pct = round(large_500w_cnt / amt_sum_all * 100.0, 2) if amt_sum_all > 0 else 0.0

    # Aggregate cleaned sample notices
    sector_counter: Dict[str, int] = {}
    region_counter: Dict[str, int] = {}
    ptype_counter: Dict[str, int] = {}
    itype_counter: Dict[str, int] = {}
    winner_stats: Dict[str, Dict[str, Any]] = {}
    buyer_stats: Dict[str, Dict[str, Any]] = {}
    agent_counter: Dict[str, int] = {}
    notice_rows: List[Dict[str, Any]] = []
    win_notice_count = 0
    total_win_awards = 0
    disclosed_amt_sum = 0.0
    disclosed_amt_n = 0

    for idx, item in enumerate(cleaned_items, start=1):
        title = _text(item.get("biddingAnncTitle") or item.get("title"))
        itype = _text(item.get("biddingInfoType") or item.get("infoType"), "其他")
        ptype = _text(item.get("biddingProjectType"), "未分类")
        pdate = _text(item.get("biddingPublishTime") or item.get("publishDate"))[:10]
        reg = _norm_province(item.get("biddingRegion") or item.get("projectRegion"))
        purch_raw = item.get("biddingPurchasingInfoList") or item.get("purchasingBidderList") or []
        win_raw = item.get("biddingWinningInfoList") or item.get("winningBidderList") or []
        agent_raw = item.get("biddingAgentInfoList") or []
        subjs = [str(s).strip() for s in (item.get("biddingSubjectMatter") or item.get("subjectMatterList") or []) if str(s).strip()]
        subj_str = "、".join(subjs[:3]) or "-"

        amt = _float_num(item.get("biddingWinningVolume") or item.get("projectAmount") or item.get("biddingProjectAmount"))
        if amt is not None and amt > 0:
            disclosed_amt_sum += amt
            disclosed_amt_n += 1

        sector = _classify_buyer_sector(purch_raw, title)
        sector_counter[sector] = sector_counter.get(sector, 0) + 1
        region_counter[reg] = region_counter.get(reg, 0) + 1
        ptype_counter[ptype] = ptype_counter.get(ptype, 0) + 1
        itype_counter[itype] = itype_counter.get(itype, 0) + 1

        buyers = _extract_org_names(purch_raw)
        winners = _extract_org_names(win_raw)
        agents = _extract_org_names(agent_raw)

        for ag in agents:
            agent_counter[ag] = agent_counter.get(ag, 0) + 1
        for b in buyers:
            if is_agency_name(b):
                continue
            bs = buyer_stats.setdefault(b, {"count": 0, "sector": sector, "region": reg, "latest_date": "", "amount_wan": 0.0})
            bs["count"] += 1
            if pdate > bs["latest_date"]:
                bs["latest_date"] = pdate
            if amt is not None and amt > 0:
                bs["amount_wan"] += amt

        if winners:
            win_notice_count += 1
            for w in winners:
                if is_agency_name(w):
                    continue
                total_win_awards += 1
                ws = winner_stats.setdefault(
                    w, {"wins": 0, "amount_wan": 0.0, "regions": {}, "subjects": [], "latest_date": "", "buyers": []}
                )
                ws["wins"] += 1
                if amt is not None and amt > 0:
                    ws["amount_wan"] += amt
                ws["regions"][reg] = ws["regions"].get(reg, 0) + 1
                if pdate > ws["latest_date"]:
                    ws["latest_date"] = pdate
                if subj_str != "-" and subj_str not in ws["subjects"] and len(ws["subjects"]) < 3:
                    ws["subjects"].append(subj_str)
                for b in buyers[:1]:
                    if b not in ws["buyers"] and len(ws["buyers"]) < 3:
                        ws["buyers"].append(b)

        notice_rows.append({
            "index": idx,
            "publish_date": pdate,
            "info_type": itype,
            "project_type": ptype,
            "title": title,
            "region": reg,
            "sector": sector,
            "buyer": "、".join(buyers[:2]) or "-",
            "winner": "、".join(winners[:2]) or "-",
            "agent": "、".join(agents[:1]) or "-",
            "amount_wan": round(amt, 2) if amt is not None and amt > 0 else None,
            "amount_display": _fmt_wan(amt),
            "subject": subj_str,
        })

    # Winner leaderboard & CR3/CR5
    top_winners: List[Dict[str, Any]] = []
    for wname, st in sorted(winner_stats.items(), key=lambda kv: (-kv[1]["wins"], -kv[1]["amount_wan"], kv[0]))[:25]:
        share = round(st["wins"] / max(1, total_win_awards) * 100.0, 2)
        top_regs = "、".join(k for k, _ in sorted(st["regions"].items(), key=lambda kv: -kv[1])[:3])
        top_winners.append({
            "winner": wname,
            "win_count": st["wins"],
            "share_pct": share,
            "share_display": f"约 {share:.2f}%",
            "amount_wan": round(st["amount_wan"], 2) if st["amount_wan"] > 0 else None,
            "amount_display": _fmt_wan(st["amount_wan"]),
            "regions": top_regs or "-",
            "latest_date": st["latest_date"] or "-",
            "subjects": "；".join(st["subjects"][:2]) or "-",
            "buyers": "、".join(st["buyers"][:2]) or "-",
        })
    cr3_pct = round(sum(x["win_count"] for x in top_winners[:3]) / max(1, total_win_awards) * 100.0, 2) if total_win_awards > 0 else 0.0
    cr5_pct = round(sum(x["win_count"] for x in top_winners[:5]) / max(1, total_win_awards) * 100.0, 2) if total_win_awards > 0 else 0.0

    top_buyers = [
        {
            "buyer": k,
            "count": v["count"],
            "sector": v["sector"],
            "region": v["region"],
            "amount_display": _fmt_wan(v["amount_wan"]),
            "latest_date": v["latest_date"] or "-",
        }
        for k, v in sorted(buyer_stats.items(), key=lambda kv: (-kv[1]["count"], -kv[1]["amount_wan"], kv[0]))[:20]
    ]
    top_agents = [
        {"agent": k, "count": v}
        for k, v in sorted(agent_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]
    sector_dist = [
        {"name": k, "value": v, "pct": round(v / max(1, len(cleaned_items)) * 100.0, 2)}
        for k, v in sorted(sector_counter.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    region_dist = [
        {"name": k, "count": v, "pct": round(v / max(1, len(cleaned_items)) * 100.0, 2)}
        for k, v in sorted(region_counter.items(), key=lambda kv: (-kv[1], kv[0]))
        if k != "未披露"
    ]
    ptype_dist = [{"name": k, "count": v} for k, v in sorted(ptype_counter.items(), key=lambda kv: (-kv[1], kv[0]))]
    itype_dist = [{"name": k, "count": v} for k, v in sorted(itype_counter.items(), key=lambda kv: (-kv[1], kv[0]))]

    # Executive Highlights (4 crisp conclusion cards)
    exec_cards: List[Dict[str, str]] = []
    if half_growth_pct is not None:
        mom_txt = f"近6个月（{curr6:,}条）较前6个月（{prev6:,}条）变化 {half_growth_pct:+.2f}%"
        tone_m = "ok" if half_growth_pct > 5 else ("warn" if half_growth_pct < -10 else "navy")
    else:
        mom_txt = monthly_hint
        tone_m = "navy"
    if complete_months:
        month_title = f"近12个月累计 {total_copy}，峰值月 {peak_m['month']}"
        month_body = f"「{keyword}」近12个月公开标讯累计 {total_copy}，{mom_txt}。"
    else:
        month_title = "月度计数有缺口，近12个月总量待补齐"
        month_body = f"「{keyword}」{monthly_hint}。补齐各月计数后再比较峰值和前后半年增速。"
    exec_cards.append({
        "tone": tone_m,
        "tag": "行业景气度走势",
        "title": month_title,
        "body": month_body,
    })
    top_sec_txt = "、".join(f"「{s['name']}」({s['pct']:.2f}%)" for s in sector_dist[:3]) or "-"
    ptype_txt = "、".join(f"{x['name']}({x['count']}条)" for x in ptype_dist[:3]) or "-"
    exec_cards.append({
        "tone": "navy",
        "tag": "甲方结构与项目形态",
        "title": f"核心需求集中在{sector_dist[0]['name'] if sector_dist else '政企客户'}",
        "body": f"近期 {len(cleaned_items)} 条有效样本中，采购甲方以 {top_sec_txt} 为主；项目类型以{ptype_txt}构成。",
    })
    if amt_rows and amt_sum_all > 0:
        b_txt = "、".join(f"{r['range']}({r['count']:,}条)" for r in amt_rows)
        exec_cards.append({
            "tone": "accent",
            "tag": "价格带与大额门槛",
            "title": f"500万元以上中大型项目占比约 {large_500w_pct:.2f}%",
            "body": f"全市场金额分档检索分布为：{b_txt}（推算口径）；并已对 {detail_enriched_count} 条重点中标公告补充穿透真实中标额（披露合计 {_fmt_wan(disclosed_amt_sum)}）。",
        })
    if top_winners:
        w_txt = "、".join(f"「{w['winner']}」({w['win_count']}次)" for w in top_winners[:3])
        reg_top3_txt = "、".join(f"{r['name']}({r['count']}条)" for r in region_dist[:3]) or "-"
        conc_desc = "头部集中度偏高，需聚焦差异化细分或生态合作" if cr5_pct >= 30 else "中标企业分布较分散，建议分别核对各地区的采购频次和准入要求"
        exec_cards.append({
            "tone": "ok" if cr5_pct < 30 else "warn",
            "tag": "竞争格局与中标玩家",
            "title": f"样本中标玩家 CR3 约 {cr3_pct:.2f}% / CR5 约 {cr5_pct:.2f}%",
            "body": f"从 {win_notice_count} 条含中标结果公告中识别出 {len(winner_stats)} 家活跃中标企业，头部包括 {w_txt}；{conc_desc}。区域热度前三为{reg_top3_txt}。",
        })

    # Hygiene summary
    raw_tot = sum(int(a.get("raw_count") or 0) for a in (hygiene_audits or [])) or len(cleaned_items)
    clean_tot = len(cleaned_items)
    dedup_tot = sum(int(a.get("dedup_removed") or 0) for a in (hygiene_audits or []))
    hygiene = {
        "raw_records": raw_tot,
        "clean_records": clean_tot,
        "dedup_removed": dedup_tot,
        "detail_enriched": detail_enriched_count,
        "findings_and_actions": [
            {
                "问题类型": "跨平台转载与多阶段重复公告清洗",
                "发现情况": f"行业多页采集原始标讯 {raw_tot} 条，检出跨站点重复与同项目阶段重复 {dedup_tot} 条。",
                "处理方式": f"已去重保留 {clean_tot} 条有效独立标讯进入甲方结构、区域分布与中标玩家统计。",
            },
            {
                "问题类型": "检索列表金额缺失补齐与中标结果精准过滤",
                "发现情况": f"招投标公开检索列表页默认不含项目金额字段，且混合返回招标/采购意向/中标等多类公告。",
                "处理方式": f"采用全市场四档金额区间检索统计整体价格带，并对前 {detail_enriched_count} 条核心中标公告逐条补查公告详情还原真实中标额；同步本地筛出 {win_notice_count} 条含明确中标人的结果公告构建玩家份额榜。",
            },
            {
                "问题类型": "甲方机构类型补全与代理机构隔离",
                "发现情况": "部分采购单位记录未标注行业归类，且少量条目将招标代理机构写入采购方列表。",
                "处理方式": "优先采信原始机构分类标签并对未标注单位按规范名称词典归类；活跃甲方排行已自动剔除招标代理机构干扰。",
            },
        ],
        "summary_text": f"近12个月公开标讯总量 {total_copy}，分页采集并清洗有效样本 {clean_tot} 条（去重 {dedup_tot} 条），并对 {detail_enriched_count} 条核心中标公告补齐真实中标额。",
    }

    mkt_attn_points = [
        "公开性边界：仅覆盖公开招投标公示渠道，未公开的线下集采、单一来源未公示项目不在统计范围内。",
        "统计口径分层：12个月景气曲线与四档金额区间取自全市场区间总量计数（单区间上限1000条）；中标玩家份额（CR3/CR5 标注约/推算）与区域热度基于近期分页样本统计，代表近期活跃竞争态势。",
        "金额补齐口径：列表页未披露金额的公告标注为“-”，不作零值处理；重点中标公告已穿透详情提取真实中标金额。",
        "适用场景：服务于市场分析、区域选点、客群定位与标杆玩家追踪，重大投资或立项请结合线下渠道访谈复核。",
    ]
    caliber_formal = {
        "data_scope": (
            f"分析行业为「{keyword}」，区域范围为{region_label}。近12个月公开标讯总量 {total_copy}（{monthly_hint}）。"
            f"甲方结构、区域热度与竞争玩家格局基于近期分页采集并去重后的 {clean_tot} 条标讯样本（其中含中标结果 {win_notice_count} 条，详情补齐金额 {detail_enriched_count} 条）。"
        ),
        "reference_basis": "公开招投标公告多维检索、按月时间切片总量统计、金额分档检索及招投标公告详情公开信息。",
        "attention_points": mkt_attn_points,
        "attention_text": " ".join(f"{i}. {p}" for i, p in enumerate(mkt_attn_points, start=1)),
    }

    charts = {
        "monthly_line": {
            "type": "line",
            "x": [m["month"] for m in months],
            "series": [{"name": f"{keyword}月度标讯量", "data": [m["count"] for m in months]}],
            "area": True,
        },
        "sector_pie": {
            "type": "pie",
            "donut": True,
            "data": [{"name": s["name"], "value": s["value"]} for s in sector_dist[:7]],
        },
        "amount_bar": {
            "type": "bar",
            "names": [r["range"] for r in amt_rows],
            "values": [r["count"] for r in amt_rows],
        },
        "region_hbar": {
            "type": "bar",
            "orient": "h",
            "names": [r["name"] for r in reversed(region_dist[:10])],
            "values": [r["count"] for r in reversed(region_dist[:10])],
        },
    }

    return {
        "keyword": keyword,
        "region_label": region_label,
        "monthly_trend": months,
        "amount_distribution": amt_rows,
        "buyer_sector_dist": sector_dist,
        "region_dist": region_dist[:15],
        "project_type_dist": ptype_dist,
        "info_type_dist": itype_dist,
        "top_winners": top_winners,
        "top_buyers": top_buyers,
        "top_agents": top_agents,
        "notice_rows": notice_rows,
        "kpis": {
            **monthly_stats,
            "half_growth_pct": half_growth_pct,
            "sample_clean_count": clean_tot,
            "win_notice_count": win_notice_count,
            "unique_winners": len(winner_stats),
            "unique_buyers": len(buyer_stats),
            "cr3_pct": cr3_pct,
            "cr5_pct": cr5_pct,
            "large_500w_pct": large_500w_pct,
            "disclosed_amt_display": _fmt_wan(disclosed_amt_sum),
            "detail_enriched_count": detail_enriched_count,
            "upstream_total": upstream_total,
        },
        "executive_highlights": exec_cards,
        "charts": charts,
        "data_hygiene": hygiene,
        "caliber_formal": caliber_formal,
        "dry_run": dry_run,
    }


# --------------------------------------------------------------------------- #
# Scenario C: Pure Compliance Forensics Highlights (`compliance`)
# --------------------------------------------------------------------------- #

def build_compliance_executive_cards(
    subject_name: str,
    forensics: Mapping[str, Any],
    notices_count: int,
) -> List[Dict[str, str]]:
    """Generate 4 dedicated risk/compliance audit highlight cards (zero opportunity pitch)."""
    fk = forensics.get("summary_kpis") or {}
    profs = [p for p in (forensics.get("probed_profiles") or []) if isinstance(p, Mapping)]
    bw_links = list(forensics.get("buyer_winner_links") or [])
    group_aff = list(forensics.get("group_affiliate_bids") or [])
    ext_clues = [c for c in (forensics.get("collusion_clues") or []) if c.get("category") != "集团内关联单位同标"]
    repeats = [r for r in (forensics.get("repeat_winners") or []) if int(r.get("win_count") or 0) >= 2]
    anoms = list(forensics.get("structural_anomalies") or [])

    cur_risk_profs = [
        p for p in profs
        if (str(p.get("current_risk_flags") or "无") not in ("", "-", "无"))
        or int(p.get("current_enforcement") or 0) > 0
        or int(p.get("current_dishonest") or 0) > 0
        or int(p.get("current_limited") or 0) > 0
    ]
    hist_only_profs = [
        p for p in profs
        if p not in cur_risk_profs and (
            (str(p.get("historical_risk_flags") or "无") not in ("", "-", "无"))
            or int(p.get("historical_enforcement") or 0) > 0
            or int(p.get("historical_dishonest") or 0) > 0
            or int(p.get("historical_limited") or 0) > 0
        )
    ]
    high_risk_profs = [p for p in cur_risk_profs if p.get("compliance_grade") == "高关注"]

    cards: List[Dict[str, str]] = []
    # 1. Equity / Group Affiliate / Collusion Links
    if bw_links or group_aff or ext_clues:
        tone1 = "risk" if (bw_links or any(c.get("severity") == "高关注" for c in ext_clues)) else "warn"
        body1 = (
            f"深度穿透 {fk.get('probed_entities', len(profs))} 家核心招中标主体，检出招中标股权/高管关联 {len(bw_links)} 条、"
            f"同集团关联单位同标 {len(group_aff)} 条、外部疑点及风控提示 {len(ext_clues)} 条。"
            "同集团关联单位同标须对照《招标投标法实施条例》第34条核验是否参投同一标段或经批准联合体。"
        )
    else:
        tone1 = "ok"
        body1 = (
            f"已对 {fk.get('probed_entities', len(profs))} 家核心招中标主体完成 1–4 级股权、实控人与董监高穿透核查，"
            "当前已采集样本中暂未发现直接招中标关联或外部隐蔽关联同标线索。"
        )
    cards.append({
        "tone": tone1,
        "tag": "股权与关联同标初筛",
        "title": f"关联线索 {len(bw_links) + len(group_aff)} 条 / 疑点与提示 {len(ext_clues)} 条",
        "body": body1,
    })

    # 2. Current vs Historical Judicial Risk ("区分当前与历史")
    if cur_risk_profs:
        top_c = "、".join(
            f"「{p['name']}」({p.get('current_risk_flags')})"
            for p in cur_risk_profs[:3]
        )
        cards.append({
            "tone": "risk" if high_risk_profs else "warn",
            "tag": "当前与历史风险区分体检",
            "title": f"当前/近12月风险 {len(cur_risk_profs)} 家 ｜ 仅历史记录 {len(hist_only_profs)} 家",
            "body": (
                f"穿透 {len(profs)} 家主体中，{len(cur_risk_profs)} 家存在当前经营异常或近12个月内新增执行/失信记录（高关注 {len(high_risk_profs)} 家，重点：{top_c}），"
                f"须优先核验实时信用状态；另有 {len(hist_only_profs)} 家仅存12个月以前历史记录（近12月无新增），已与当前风险隔离展示。"
            ),
        })
    elif hist_only_profs:
        top_h = "、".join(
            f"「{p['name']}」({p.get('historical_risk_flags')})"
            for p in hist_only_profs[:3]
        )
        cards.append({
            "tone": "ok",
            "tag": "当前与历史风险区分体检",
            "title": f"当前/近12月风险 0 家 ｜ 历史记录提示 {len(hist_only_profs)} 家",
            "body": (
                f"穿透 {len(profs)} 家主体在当前工商状态及近12个月内均无经营异常、失信、限高或新增被执行记录；"
                f"另有 {len(hist_only_profs)} 家存在12个月以前的历史执行/限高记录（如 {top_h}），已按历史参考单独列示，不计入当前风险。"
            ),
        })
    else:
        cards.append({
            "tone": "ok",
            "tag": "当前与历史风险区分体检",
            "title": f"穿透 {len(profs)} 家主体当前与历史均无执行/失信记录",
            "body": f"已对 {len(profs)} 家核心合作/中标主体核查当前工商状态及历年失信、限高、被执行记录，均未检出异常，建议按年度常规复审。",
        })

    # 3. Repeat Winners & Agency Triangles
    if repeats:
        top_rep = "、".join(f"「{r['winner']}」({r['win_count']}次)" for r in repeats[:3])
        cards.append({
            "tone": "warn" if fk.get("triangle_bindings", 0) > 0 else "navy",
            "tag": "长期中标与铁三角监测",
            "title": f"多次中标 {len(repeats)} 组 / 铁三角 {fk.get('triangle_bindings', 0)} 组",
            "body": f"在 {notices_count} 条清洗后标讯中识别出同甲方多次中标配对 {len(repeats)} 组（最长连中 {fk.get('max_consecutive_years', 0)} 年），高频中标方包括 {top_rep}；检出招标人-代理-中标人高频共现 {fk.get('triangle_bindings', 0)} 组。",
        })
    else:
        cards.append({
            "tone": "navy",
            "tag": "长期中标与铁三角监测",
            "title": f"核查 {notices_count} 条标讯，中标分散度良好",
            "body": f"当前分页样本中未见明显单一中标方长期垄断或代理机构高频绑定异常（同台竞标配对 {fk.get('co_bidding_pairs', 0)} 组），可按需扩大历史分页范围深化回溯。",
        })

    # 4. Procedural / Structural Anomalies
    cards.append({
        "tone": "warn" if anoms else "ok",
        "tag": "程序时序与门槛核验",
        "title": f"结构与时序异常提醒 {len(anoms)} 条",
        "body": (
            f"围绕截标窗口（<5天）、紧贴法定门槛金额及30天同标的连续拆标检出 {len(anoms)} 条程序异常提醒，建议优先抽查标段招标文件与评标记录原件。"
            if anoms
            else "当前已获取公告样本未检出超短截标窗口、贴线门槛或短期高频拆标信号；受公开公告字段披露度限制，涉及非公开标段仍需结合内审底稿核验。"
        ),
    })
    return cards


# --------------------------------------------------------------------------- #
# Dry-run generators for compare & market modes
# --------------------------------------------------------------------------- #

def build_dry_run_compare_model(names: Sequence[str]) -> Dict[str, Any]:
    cnames = [n.strip() for n in names if n and n.strip()]
    if len(cnames) < 2:
        cnames = ["示例医疗科技股份有限公司", "对照影像设备股份有限公司"]
    inputs = []
    for idx, nm in enumerate(cnames[:4]):
        scale = 1.0 if idx == 0 else (1.35 if idx == 1 else 0.8)
        inputs.append({
            "name": nm,
            "bidding_total": int(180 * scale),
            "base_info": {"regCapital": f"{int(50000 * scale)}万元", "foundTime": f"{2008 + idx * 3}-05-12"},
            "win_stats": {
                "winbidTrend": [
                    {"year": "2021", "count": int(60 * scale)},
                    {"year": "2022", "count": int(82 * scale)},
                    {"year": "2023", "count": int(105 * scale)},
                    {"year": "2024", "count": int(140 * scale)},
                    {"year": "2025", "count": int(195 * scale)},
                    {"year": "2026", "count": int(160 * scale)},
                ],
                "winbidAmountStatList": [
                    {"range": "10万以下", "percent": 6.5, "count": 20},
                    {"range": "10万~50万", "percent": 21.5, "count": 65},
                    {"range": "50万~100万", "percent": 20.0, "count": 60},
                    {"range": "100万~500万", "percent": round(34.0 + idx * 3.0, 2), "count": 108},
                    {"range": "500万及以上", "percent": round(18.0 - idx * 3.0, 2), "count": 50},
                ],
                "winbidAreaStat": [
                    {"area": "广东省", "count": int(95 * scale)},
                    {"area": "江苏省", "count": int(80 * scale)},
                    {"area": "四川省", "count": int(70 * scale)},
                    {"area": "上海", "count": int(65 * scale)},
                    {"area": "浙江省", "count": int(55 * scale)},
                ],
                "winbidStatList": [
                    {"subjectMatter": "医疗影像设备", "count": int(90 * scale), "percent": 24.5},
                    {"subjectMatter": "设备维保服务", "count": int(45 * scale), "percent": 12.2},
                    {"subjectMatter": "生命信息监护仪", "count": int(35 * scale), "percent": 9.5},
                ],
            },
            "raw_items": [
                {
                    "role": "中标",
                    "infoType": "中标公告",
                    "publishDate": "2026-09-12",
                    "projectAmount": 320.0 + idx * 45,
                    "projectRegion": {"province": "北京市"},
                    "title": f"【样例演练】示例三甲医院大型影像设备采购项目",
                    "subjectMatterList": ["医疗影像设备"],
                    "purchasingBidderList": [{"name": "示例大学附属第一医院"}],
                },
                {
                    "role": "中标",
                    "infoType": "中标公告",
                    "publishDate": "2026-08-20",
                    "projectAmount": 185.0,
                    "projectRegion": {"province": "广东省" if idx == 0 else "江苏省"},
                    "title": f"【样例演练】区域中心医院设备维保项目（{idx + 1}）",
                    "subjectMatterList": ["设备维保服务"],
                    "purchasingBidderList": [{"name": f"示例市第{idx + 1}人民医院"}],
                },
            ],
        })
    return build_competitor_compare_model(inputs, dry_run=True)


def build_dry_run_market_model(keyword: str) -> Dict[str, Any]:
    kw = keyword or "智算中心"
    months = [
        {"month": m, "count": c}
        for (m, _, _), c in zip(_last_12_month_ranges(), [62, 68, 75, 84, 92, 108, 115, 128, 146, 162, 178, 195])
    ]
    buckets = [
        {"range": "100万以下", "count": 410},
        {"range": "100万~500万", "count": 320},
        {"range": "500万~2000万", "count": 190},
        {"range": "2000万以上", "count": 80},
    ]
    items = [
        {
            "biddingAnncTitle": f"【样例演练】某省算力枢纽{kw}GPU服务器及液冷机柜采购项目中标公告",
            "biddingInfoType": "中标公告",
            "biddingProjectType": "货物",
            "biddingPublishTime": "2026-11-18",
            "biddingRegion": {"province": "上海市"},
            "biddingPurchasingInfoList": [{"name": "示例算力科技有限公司", "oeEnterpriseType": {"first": ["国央企业"]}}],
            "biddingWinningInfoList": [{"name": "示例智算集成股份有限公司"}],
            "biddingAgentInfoList": [{"name": "示例招标咨询有限公司"}],
            "biddingWinningVolume": "1850.00万元",
            "biddingSubjectMatter": ["算力服务器", "液冷机柜"],
        },
        {
            "biddingAnncTitle": f"【样例演练】某高校{kw}大模型训练集群建设项目结果公告",
            "biddingInfoType": "中标公告",
            "biddingProjectType": "服务",
            "biddingPublishTime": "2026-11-05",
            "biddingRegion": {"province": "广东省"},
            "biddingPurchasingInfoList": [{"name": "示例理工大学", "oeEnterpriseType": {"first": ["教育单位"]}}],
            "biddingWinningInfoList": [{"name": "示例云计算有限公司"}],
            "biddingWinningVolume": "640.50万元",
            "biddingSubjectMatter": ["大模型训练集群"],
        },
    ]
    return build_market_landscape_model(
        keyword=kw,
        region_label="全国",
        monthly_slices=months,
        amount_buckets=buckets,
        cleaned_items=items,
        upstream_total=1000,
        detail_enriched_count=2,
        dry_run=True,
    )
