#!/usr/bin/env python3
"""Domain data model for bidding dual portraits, AI-driven opportunity analysis & deliverables."""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from bidding_forensics import build_bidding_forensics
from bidding_hygiene import (
    audit_potential_row,
    format_cycle_interval,
    normalize_date_str,
    normalize_entity_key,
    parse_clean_amount_wan,
)
from bidding_profiles import build_dual_bidding_profiles


_PROVINCE_RE = re.compile(
    r"^(北京市|上海市|天津市|重庆市|黑龙江省?|吉林省?|辽宁省?|河北省?|山西省?|陕西省?|"
    r"甘肃省?|青海省?|山东省?|江苏省?|浙江省?|安徽省?|福建省?|江西省?|河南省?|湖北省?|"
    r"湖南省?|广东省?|海南省?|四川省?|贵州省?|云南省?|台湾省?|内蒙古(?:自治区)?|"
    r"广西(?:壮族自治区)?|西藏(?:自治区)?|宁夏(?:回族自治区)?|新疆(?:维吾尔自治区)?|香港|澳门)"
)


def _text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        s = value.strip()
        if s.startswith("{") or s.startswith("["):
            try:
                decoded = json.loads(s)
                if isinstance(decoded, (dict, list)):
                    return _text(decoded, limit=limit)
            except (ValueError, TypeError):
                pass
    elif isinstance(value, dict):
        for key in ("name", "value", "province", "city", "district", "address"):
            if key in value and value[key]:
                parts = [
                    str(value[k]).strip()
                    for k in ("province", "city", "district", "county", "address", "value", "name")
                    if value.get(k) not in (None, "", [], {})
                ]
                s = " ".join(dict.fromkeys(parts)) if parts else str(value[key]).strip()
                break
        else:
            s = " ".join(str(v).strip() for v in value.values() if v not in (None, "", [], {}))
    elif isinstance(value, list):
        s = "、".join(_text(x) for x in value if x not in (None, "", [], {}))
    else:
        s = str(value).strip()
    if limit and len(s) > limit:
        return s[: limit - 1].rstrip() + "…"
    return s


def _display(value: Any, limit: int = 0) -> str:
    t = _text(value, limit=limit)
    return t if t else "-"


def parse_amount_wan(value: Any) -> Optional[float]:
    """Parse monetary text in 万元 or 元/亿元 into numeric 万元; preserve 0.0."""
    if value in (None, "", "-", "—"):
        return None
    if isinstance(value, dict):
        value = value.get("value") or value.get("amount")
        if value in (None, "", "-"):
            return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).replace(",", "").strip()
    if not s or s == "-":
        return None
    m = re.search(r"(-?\d+(?:\.\d+)?)", s)
    if not m:
        return None
    num = float(m.group(1))
    if "亿" in s:
        return round(num * 10000.0, 4)
    if "万" in s:
        return round(num, 4)
    if "元" in s:
        return round(num / 10000.0, 4)
    return round(num, 4)


def _extract_province(region: str) -> str:
    s = str(region or "").strip()
    if not s or s == "-":
        return "未标注地区"
    for prefix in ("中国", "中国 "):
        if s.startswith(prefix):
            s = s[len(prefix):].strip()
    m = _PROVINCE_RE.match(s)
    if m:
        token = m.group(1)
        if token.endswith("省"):
            return token
        if token in {"北京", "上海", "天津", "重庆"}:
            return token + "市"
        return token
    first = s.split()[0]
    return first[:12] if first else "未标注地区"


def _first_list(payload: Any) -> List[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("resultList", "list", "items", "records", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                return val
    return []


def normalize_potential_opportunities(
    raw: Any,
    detail_map: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Normalize `bid_bigdata_potential_opportunities` response rows with anomaly & credibility audit."""
    detail_map = detail_map or {}
    out: List[Dict[str, Any]] = []
    for idx, item in enumerate(_first_list(raw), start=1):
        if not isinstance(item, dict):
            continue
        annc_id = _text(item.get("latestBiddingAnncId"))
        detail = detail_map.get(annc_id) if annc_id else None
        contact_hint = "-"
        if isinstance(detail, dict):
            contacts = []
            for key in ("purchasingBidderList", "biddingPurchasingInfoList", "biddingAgentInfoList"):
                for c in _first_list(detail.get(key)):
                    if isinstance(c, dict):
                        cname = _text(c.get("name"))
                        cphone = _text(c.get("phone") or c.get("tel") or c.get("contact"))
                        if cname or cphone:
                            contacts.append(f"{cname or '-'}({cphone or '无电话'})")
            if contacts:
                contact_hint = "；".join(dict.fromkeys(contacts[:2]))
        interval_raw = item.get("biddingInterval")
        months = item.get("biddingIntervalMonth")
        cycle_label = format_cycle_interval(interval_raw, months)
        recent_raw = item.get("recent3TimesDate")
        recent_str = (
            "、".join(_text(x) for x in recent_raw if _text(x))
            if isinstance(recent_raw, list)
            else _display(recent_raw)
        )
        latest_amt = item.get("latestBiddingAmount")
        latest_amt_wan, _ = parse_clean_amount_wan(latest_amt, zero_is_undisclosed=True)
        latest_amt_disp = f"{latest_amt_wan:,.2f} 万元" if latest_amt_wan is not None else "-"
        avg_vol_raw = item.get("avgTotalVolume")
        avg_vol_wan, _ = parse_clean_amount_wan(avg_vol_raw, zero_is_undisclosed=True)
        avg_vol_disp = (
            f"{avg_vol_wan:,.2f} 万元"
            if avg_vol_wan is not None
            else (_display(avg_vol_raw) if avg_vol_raw not in (0, 0.0, "0", "0.0") else "-")
        )

        audit = item.get("_opportunity_audit") if isinstance(item.get("_opportunity_audit"), Mapping) else audit_potential_row(item)
        flags = list(audit.get("flags") or [])
        is_distorted = bool(audit.get("is_distorted"))
        credibility = str(audit.get("credibility") or "高可信（周期规律较稳健）")

        ent_name = _display(item.get("name") or item.get("enterpriseName") or item.get("enterprise"))
        raw_sm = item.get("subjectMatter") if item.get("subjectMatter") not in (None, "", []) else item.get("subjectMatterList")
        if isinstance(raw_sm, list):
            sm_disp = "、".join(_text(x) for x in raw_sm if _text(x)) or "-"
        else:
            sm_disp = _display(raw_sm, limit=120)
        b_cnt = item.get("biddingCount") if item.get("biddingCount") is not None else item.get("biddingTimes")
        out.append({
            "index": idx,
            "enterprise": ent_name,
            "name_id": _text(item.get("nameId")),
            "project_type": _display(item.get("projectType")),
            "subject_matter": sm_disp,
            "cycle_label": cycle_label,
            "bidding_interval_month": round(float(months), 2) if isinstance(months, (int, float)) else None,
            "next_purchase_date": _display(item.get("nextPurchaseDate")),
            "recent_3_dates": recent_str or "-",
            "bidding_count": b_cnt if b_cnt is not None else "-",
            "avg_total_volume": avg_vol_disp,
            "latest_amount": latest_amt_disp,
            "latest_amount_wan": latest_amt_wan,
            "latest_title": _display(item.get("latestBiddingTitle") or item.get("latestBiddingAnncTitle"), limit=120),
            "latest_time": _display(item.get("latestBiddingTime") or item.get("latestBiddingAnncPublishTime")),
            "latest_annc_id": annc_id or "-",
            "contact_hint": contact_hint if contact_hint != "-" else _display(item.get("contactHint")),
            "credibility": credibility,
            "credibility_level": credibility,
            "is_distorted": is_distorted,
            "anomaly_flags": flags,
            "anomaly_note": "；".join(flags) if flags else "未发现明显重复或异常周期干扰",
            "follow_status": "疑似异常-待复核" if is_distorted else "待核实",
            "source_tag": "同品类周期甲方",
        })
    return out


def _synthesize_l3_repeat_opportunities(
    raw_items: Iterable[Any],
    subject_name: str,
) -> List[Dict[str, Any]]:
    """Derive repeat-purchase leads strictly on project-deduplicated history (excluding multi-stage/corrective duplicates)."""
    by_buyer: Dict[str, List[Dict[str, Any]]] = {}
    subj_key = normalize_entity_key(subject_name)
    seen_project_keys: set[str] = set()

    for idx, raw in enumerate(raw_items):
        if not isinstance(raw, Mapping):
            continue
        # Skip multi-stage duplicates & corrective/cancel notices so one project is never counted twice!
        if raw.get("_lifecycle_duplicate") or raw.get("_is_corrective"):
            continue
        pk = str(raw.get("_project_group_key") or f"row:{idx}")
        if pk in seen_project_keys:
            continue
        seen_project_keys.add(pk)

        buyers_raw = raw.get("purchasingBidderList") or raw.get("biddingPurchasingInfoList") or []
        bnames: List[str] = []
        if isinstance(buyers_raw, list):
            for el in buyers_raw:
                nm = _text(el.get("name") if isinstance(el, Mapping) else el)
                if nm and nm != "-" and normalize_entity_key(nm) != subj_key:
                    bnames.append(nm)
        if not bnames:
            continue
        pub_str, _ = normalize_date_str(raw.get("publishDate") or raw.get("biddingPublishTime"))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", pub_str):
            continue
        title = _display(raw.get("title") or raw.get("biddingAnncTitle"), limit=120)
        subj_list = raw.get("subjectMatterList") or raw.get("biddingSubjectMatter") or []
        subj_str = _display(subj_list, limit=80) if subj_list else _display(raw.get("infoType") or raw.get("biddingInfoType"))
        amt_wan = None
        if not raw.get("_amount_anomaly"):
            amt_wan, _ = parse_clean_amount_wan(
                raw.get("projectAmount") or raw.get("biddingProjectAmount"),
                zero_is_undisclosed=True,
            )
        ptype = _display(raw.get("biddingProjectType") or raw.get("infoType") or "历史合作招标")
        for bn in dict.fromkeys(bnames):
            bk = normalize_entity_key(bn)
            by_buyer.setdefault(bk, []).append({
                "buyer": bn,
                "date": pub_str,
                "title": title,
                "subject": subj_str,
                "amount_wan": amt_wan,
                "ptype": ptype,
                "annc_id": _text(raw.get("biddingId")) or "-",
            })

    out: List[Dict[str, Any]] = []
    for entries in by_buyer.values():
        if len(entries) < 2:
            continue
        entries.sort(key=lambda x: x["date"])
        # Collapse projects occurring within <= 14 days into a single procurement wave
        wave_dates: List[dt.date] = []
        for e in entries:
            d = dt.date.fromisoformat(e["date"])
            if not wave_dates or (d - wave_dates[-1]).days > 14:
                wave_dates.append(d)
        if len(wave_dates) < 2:
            continue
        gaps = [(wave_dates[i] - wave_dates[i - 1]).days for i in range(1, len(wave_dates))]
        avg_days = max(15, round(sum(gaps) / len(gaps)))
        avg_months = round(avg_days / 30.0, 1)
        next_dt = (wave_dates[-1] + dt.timedelta(days=avg_days)).isoformat()
        recent3 = "、".join(d.isoformat() for d in wave_dates[-3:])
        amts = [e["amount_wan"] for e in entries if isinstance(e.get("amount_wan"), (int, float))]
        avg_vol = f"{(sum(amts) / len(amts)):,.2f} 万元" if amts else "-"
        latest = entries[-1]
        latest_amt = f"{latest['amount_wan']:,.2f} 万元" if isinstance(latest.get("amount_wan"), (int, float)) else "-"
        subj_pool = [e["subject"] for e in entries if e["subject"] and e["subject"] != "-"]
        top_subj = "、".join(dict.fromkeys(subj_pool[:3])) or "-"

        synth_row = {
            "biddingInterval": avg_days,
            "biddingIntervalMonth": avg_months,
            "recent3TimesDate": [d.isoformat() for d in wave_dates[-3:]],
            "biddingCount": len(wave_dates),
            "nextPurchaseDate": next_dt,
        }
        audit = audit_potential_row(synth_row)
        out.append({
            "index": 0,
            "enterprise": latest["buyer"],
            "name_id": "",
            "project_type": latest["ptype"],
            "subject_matter": top_subj,
            "cycle_label": format_cycle_interval(avg_days, avg_months),
            "bidding_interval_month": avg_months,
            "next_purchase_date": next_dt,
            "recent_3_dates": recent3,
            "bidding_count": len(wave_dates),
            "avg_total_volume": avg_vol,
            "latest_amount": latest_amt,
            "latest_amount_wan": latest["amount_wan"],
            "latest_title": latest["title"],
            "latest_time": latest["date"],
            "latest_annc_id": latest["annc_id"],
            "contact_hint": "-",
            "credibility": audit["credibility"],
            "credibility_level": audit["credibility"],
            "is_distorted": audit["is_distorted"],
            "anomaly_flags": audit["flags"],
            "anomaly_note": "；".join(audit["flags"]) if audit["flags"] else "已按独立项目与14天波次去重测算",
            "follow_status": "待核实",
            "source_tag": "本企历史复购推算",
        })
    out.sort(key=lambda x: (1 if x.get("is_distorted") else 0, -int(x.get("bidding_count") or 0), x.get("next_purchase_date") or "9999"))
    for idx, row in enumerate(out, start=1):
        row["index"] = idx
    return out


def normalize_purchase_leads(
    raw: Any,
    detail_map: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Normalize `bid_bigdata_purchase_search` rows with explicit active vs expired tagging."""
    detail_map = detail_map or {}
    out: List[Dict[str, Any]] = []
    for idx, item in enumerate(_first_list(raw), start=1):
        if not isinstance(item, dict):
            continue
        pid = _text(item.get("purchaseId"))
        detail = detail_map.get(pid) if pid else None
        purchaser = _display(item.get("purchaser") or item.get("enterpriseName") or item.get("buyer"))
        delivery_region = _display(item.get("deliveryRegion"))
        raw_page_sum = item.get("pageContent") or item.get("materialInfo") or item.get("pageSummary")
        page_summary = _display(re.sub(r"<[^>]+>", " ", str(raw_page_sum)), limit=160) if raw_page_sum not in (None, "", "-") else "-"
        detail_end = ""
        if isinstance(detail, dict):
            purchaser = _display(detail.get("purchaser") or detail.get("enterpriseName") or detail.get("buyer") or purchaser)
            delivery_region = _display(detail.get("deliveryRegion") or delivery_region)
            raw_det_txt = detail.get("pageContent") or detail.get("materialInfo")
            if raw_det_txt not in (None, "", "-"):
                page_summary = _display(re.sub(r"<[^>]+>", " ", str(raw_det_txt)), limit=160)
            detail_end_raw = detail.get("endDate") or detail.get("deadline")
            if detail_end_raw not in (None, "", "-"):
                detail_end, _ = normalize_date_str(detail_end_raw, allow_countdown=True)
        qty = _text(item.get("quantity") or item.get("purchaseQuantity"))
        unit = _text(item.get("unit"))
        qty_display = f"{qty} {unit}".strip() if (qty and unit and unit not in qty) else (qty or "-")
        pub_disp, _ = normalize_date_str(item.get("publishDate"))
        end_disp = item.get("_end_date_display") or detail_end
        if not end_disp or end_disp == "-":
            end_disp, _ = normalize_date_str(item.get("endDate"), allow_countdown=True)
        elif detail_end and detail_end != "-" and detail_end != end_disp and re.match(r"^\d{4}-\d{2}-\d{2}", detail_end):
            end_disp = f"{detail_end}（{end_disp}）" if ("剩余" in end_disp or "已截止" in end_disp) else detail_end

        is_expired = bool(item.get("_is_expired")) or ("已截止" in str(end_disp))
        expired_days = int(item.get("_expired_days") or 0)
        if is_expired and expired_days == 0:
            m_exp = re.search(r"已截止\s*(\d+)\s*天", str(end_disp))
            if m_exp:
                expired_days = int(m_exp.group(1))
        validity = f"已过期（截止超{expired_days}天）" if is_expired and expired_days else ("已过期" if is_expired else "在期/有效")

        out.append({
            "index": idx,
            "purchase_id": pid or "-",
            "title": _display(item.get("title"), limit=140),
            "products": _display(item.get("productNameList"), limit=120),
            "address": _display(item.get("purchaseAddress")),
            "quantity": qty_display,
            "publish_date": pub_disp,
            "end_date": end_disp or "-",
            "is_expired": is_expired,
            "expired_days": expired_days,
            "validity_status": validity,
            "purchaser": purchaser,
            "delivery_region": delivery_region,
            "page_summary": page_summary,
            "follow_status": "已过期-历史参考" if is_expired else "待核实",
            "source_tag": _text(item.get("_matched_keyword")) and f"直采线索({item.get('_matched_keyword')})" or "直采线索",
        })
    return out


def _build_dry_run_opportunities(subject_name: str, core: Mapping[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Provide clearly tagged dry-run sample leads derived from report.example.json buyers."""
    customers = [str(c.get("客户/采购方") or "").strip() for c in (core.get("customer_top") or []) if isinstance(c, dict)]
    buyers = [b for b in customers if b and b != "-"]
    if not buyers:
        buyers = [
            f"{subject_name}华东区域采购中心",
            "示例政务大数据运营有限公司",
            "示例轨道交通工程建设集团",
        ]
    templates = [
        ("工程/信息化", "智慧场站信息化运维及设备续保", "每 12 个月", 12, "2027-05-15", "2024-05-12、2025-05-14、2026-05-15", 6, "380.00 万元", "420.00 万元"),
        ("设备采购", "低压配电及智能监控设备集采", "每 18 个月", 18, "2027-03-20", "2023-09-18、2025-03-19、2026-09-20", 4, "245.00 万元", "260.50 万元"),
        ("服务运维", "年度弱电系统维保与安全巡检", "每 12 个月", 12, "2027-02-10", "2024-02-08、2025-02-09、2026-02-10", 5, "158.00 万元", "165.00 万元"),
    ]
    potentials: List[Dict[str, Any]] = []
    for idx, (ptype, subj, cycle, months, next_dt, rec3, cnt, avg_vol, latest_amt) in enumerate(templates, start=1):
        buyer = buyers[(idx - 1) % len(buyers)]
        potentials.append({
            "index": idx,
            "enterprise": buyer,
            "name_id": "",
            "project_type": ptype,
            "subject_matter": subj,
            "cycle_label": cycle,
            "bidding_interval_month": months,
            "next_purchase_date": next_dt,
            "recent_3_dates": rec3,
            "bidding_count": cnt,
            "avg_total_volume": avg_vol,
            "latest_amount": latest_amt,
            "latest_amount_wan": parse_amount_wan(latest_amt),
            "latest_title": f"{buyer}{subj}采购项目（样例）",
            "latest_time": "2026-05-18",
            "latest_annc_id": "-",
            "contact_hint": "-",
            "credibility": "高可信（样例周期稳健）",
            "credibility_level": "高可信（样例周期稳健）",
            "is_distorted": False,
            "anomaly_flags": [],
            "anomaly_note": "样例演练数据",
            "follow_status": "待核实",
            "source_tag": "样例演练",
        })
    purchases = [
        {
            "index": 1,
            "purchase_id": "SAMPLE-P01",
            "title": f"{buyers[0]}工业级数据采集网关直采需求（样例）",
            "products": "工业网关、边缘计算盒子",
            "address": "北京市海淀区",
            "quantity": "120 套",
            "publish_date": "2026-11-28",
            "end_date": "剩余 15 天",
            "is_expired": False,
            "expired_days": 0,
            "validity_status": "在期/有效",
            "purchaser": buyers[0],
            "delivery_region": "北京市",
            "page_summary": "样例演练数据：展示企业直采需求检索数据结构。",
            "follow_status": "待核实",
            "source_tag": "样例演练",
        }
    ]
    return potentials, purchases


def _raw_org_names(val: Any) -> str:
    if not isinstance(val, list):
        return "-"
    out = []
    for item in val:
        if isinstance(item, Mapping):
            n = _text(item.get("name") or item.get("enterpriseName"))
            if n and n != "-":
                out.append(n)
        elif isinstance(item, str) and item.strip() and item.strip() != "-":
            out.append(item.strip())
    return "、".join(dict.fromkeys(out)) or "-"


def _normalize_notices(core: Mapping[str, Any]) -> List[Dict[str, Any]]:
    notices: List[Dict[str, Any]] = []
    info_rows = core.get("info_records") or []
    search_rows = core.get("search_records") or []
    planned_rows = core.get("planned_records") or []

    raw_index: Dict[Any, Mapping[str, Any]] = {}
    for rit in (core.get("raw_bidding_items") or []):
        if isinstance(rit, Mapping):
            t = _text(rit.get("title") or rit.get("biddingAnncTitle"))
            d = _text(rit.get("publishDate") or rit.get("biddingPublishTime"))
            if t:
                raw_index[(t, d)] = rit
                raw_index.setdefault(t, rit)

    idx = 0
    for row in search_rows:
        if not isinstance(row, dict):
            continue
        idx += 1
        title = _display(row.get("公告标题"))
        pub_d = _display(row.get("发布时间") or row.get("公告时间"))
        raw_match = raw_index.get((title, pub_d)) or raw_index.get(title) or {}
        region = _display(row.get("项目地区"))
        amt_disp = _display(row.get("项目金额"))
        amt_anom = _text(raw_match.get("_amount_anomaly"))
        notices.append({
            "index": idx,
            "record_kind": "市场公告",
            "title": title,
            "info_type": _display(row.get("公告类型")),
            "role_or_project_type": _display(row.get("项目类型")),
            "region": region,
            "region_province": _extract_province(region),
            "amount_display": amt_disp,
            "amount_wan": None if amt_anom else parse_amount_wan(amt_disp),
            "amount_anomaly": amt_anom,
            "lifecycle_duplicate": bool(raw_match.get("_lifecycle_duplicate")),
            "currency": _display(row.get("币种")),
            "publish_date": pub_d,
            "end_date": _display(row.get("截止时间") or raw_match.get("biddingEndTime") or raw_match.get("endDate")),
            "buyer": _display(row.get("采购单位")) if row.get("采购单位") not in (None, "", "-") else _raw_org_names(raw_match.get("biddingPurchasingInfoList") or raw_match.get("purchasingBidderList")),
            "winner": _display(row.get("中标单位")) if row.get("中标单位") not in (None, "", "-") else _raw_org_names(raw_match.get("biddingWinningInfoList")),
            "agent": _display(row.get("招标代理")) if row.get("招标代理") not in (None, "", "-") else _raw_org_names(raw_match.get("biddingAgentInfoList")),
            "subject_matter": _display(row.get("项目类型")),
            "project_code": _display(row.get("项目编号") or raw_match.get("biddingProjectID")),
            "has_file": _display(row.get("有附件")),
            "relevance": _display(row.get("关键词相关性")),
            "follow_status": "待核实",
        })

    for row in info_rows:
        if not isinstance(row, dict):
            continue
        idx += 1
        title = _display(row.get("公告标题"))
        pub_d = _display(row.get("公告时间"))
        raw_match = raw_index.get((title, pub_d)) or raw_index.get(title) or {}
        region = _display(row.get("项目地区"))
        amt_disp = _display(row.get("项目金额"))
        amt_anom = _text(raw_match.get("_amount_anomaly"))
        notices.append({
            "index": idx,
            "record_kind": "企业参与公告",
            "title": title,
            "info_type": _display(row.get("公告类型")),
            "role_or_project_type": _display(row.get("招投标角色")),
            "region": region,
            "region_province": _extract_province(region),
            "amount_display": amt_disp,
            "amount_wan": None if amt_anom else parse_amount_wan(amt_disp),
            "amount_anomaly": amt_anom,
            "lifecycle_duplicate": bool(raw_match.get("_lifecycle_duplicate")),
            "currency": "人民币" if amt_disp != "-" and "人民币" in amt_disp else "-",
            "publish_date": pub_d,
            "end_date": _display(raw_match.get("biddingEndTime") or raw_match.get("endDate")),
            "buyer": _raw_org_names(raw_match.get("biddingPurchasingInfoList") or raw_match.get("purchasingBidderList")),
            "winner": _raw_org_names(raw_match.get("biddingWinningInfoList")),
            "agent": _raw_org_names(raw_match.get("biddingAgentInfoList")),
            "subject_matter": _display(row.get("标的物")),
            "project_code": _display(raw_match.get("biddingProjectID")),
            "has_file": "-",
            "relevance": "-",
            "follow_status": "待核实",
        })

    for row in planned_rows:
        if not isinstance(row, dict):
            continue
        idx += 1
        region = _display(row.get("建设地点"))
        notices.append({
            "index": idx,
            "record_kind": "拟建项目",
            "title": _display(row.get("项目名称")),
            "info_type": "拟建项目",
            "role_or_project_type": "拟建审批",
            "region": region,
            "region_province": _extract_province(region),
            "amount_display": "-",
            "amount_wan": None,
            "amount_anomaly": "",
            "lifecycle_duplicate": False,
            "currency": "-",
            "publish_date": _display(row.get("发布时间")),
            "end_date": _display(row.get("评审时间")),
            "buyer": "-",
            "winner": "-",
            "agent": "-",
            "subject_matter": _display(row.get("待采设备")),
            "project_code": "-",
            "has_file": "-",
            "relevance": "-",
            "follow_status": "待核实",
        })
    return notices


def _count_dist(items: Iterable[str], limit: int = 10) -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    for item in items:
        label = str(item or "").strip()
        if not label or label == "-":
            continue
        counts[label] = counts.get(label, 0) + 1
    ranked = sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:limit]
    total = sum(v for _, v in ranked)
    return [
        {"name": k, "value": v, "share": f"{(v / total * 100):.1f}%" if total else "-"}
        for k, v in ranked
    ]


def _dist_from_core(rows: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(rows, list):
        return out
    for r in rows[:10]:
        if not isinstance(r, dict):
            continue
        name = _text(r.get("名称") or r.get("客户/采购方") or r.get("角色") or r.get("信息类型"))
        val_raw = r.get("数量") if "数量" in r else r.get("出现次数")
        try:
            val = float(val_raw)
        except (TypeError, ValueError):
            continue
        if name:
            out.append({"name": name, "value": int(val) if val.is_integer() else val, "share": _display(r.get("占比"))})
    return out


def build_formal_caliber_spec(
    payload: Mapping[str, Any],
    *,
    subject_name: str,
    notices: Sequence[Mapping[str, Any]],
    pagination_list: Sequence[Mapping[str, Any]],
    enabled_modules: Mapping[str, bool],
    search_mode: bool,
    dry_run: bool,
) -> Dict[str, Any]:
    """Build formal report-grade 「口径与边界」 directly listing 数据范围 / 参考依据 / 需要注意的点."""
    data_source = payload.get("data_source") or {}
    products = [str(p.get("name")) for p in (data_source.get("products") or []) if isinstance(p, Mapping) and p.get("name")]

    pub_dates = sorted(
        str(n.get("publish_date"))
        for n in notices
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(n.get("publish_date") or ""))
    )
    date_span = f"{pub_dates[0]} 至 {pub_dates[-1]}" if len(pub_dates) >= 2 else (pub_dates[0] if pub_dates else "以公开历史统计区间为准")

    pag_notes: List[str] = []
    has_truncation = False
    for pg in pagination_list:
        if not isinstance(pg, Mapping):
            continue
        prod = str(pg.get("product") or "")
        tot = pg.get("total")
        fetched = pg.get("fetched")
        if prod and tot not in (None, "", "-") and fetched not in (None, "", "-"):
            pag_notes.append(f"{prod}（样本 {fetched} 条 / 公开总量 {tot} 条）")
            try:
                if int(tot) > int(fetched):
                    has_truncation = True
            except (TypeError, ValueError):
                pass

    scope_parts = [
        f"分析对象为「{subject_name}」（{'按关键词归集招投标公告' if search_mode else '按企业主体归集招投标与拟建记录'}）"
    ]
    if products:
        scope_parts.append(f"覆盖模块包括{'、'.join(products)}")
    if notices:
        scope_parts.append(f"明细时间跨度覆盖 {date_span}")
    if pag_notes:
        scope_parts.append("明细覆盖口径：" + "；".join(pag_notes))
    data_scope_text = "；".join(scope_parts) + "。"
    if dry_run:
        data_scope_text = "【样例演练】" + data_scope_text

    ref_items = [
        "全国及各省市公共资源交易平台、中国政府采购网及企业招采平台公开公示的招标、中标、候选人公示与拟建项目审批信息",
        "公开招投标统计聚合维度（中标/招标/采购的标的、金额区间、区域分布与年度趋势）",
    ]
    if enabled_modules.get("potential_enabled") or enabled_modules.get("purchase_enabled"):
        ref_items.append("公开历史采购周期记录及企业自主直采需求公告")
    if enabled_modules.get("deep_probe_enabled"):
        ref_items.append("公开企业工商登记、股权穿透（1–4级）、董监高及司法风险公开信息，以及《中华人民共和国招标投标法实施条例》相关合规条款")
    reference_basis_text = "；".join(ref_items) + "。"

    attention_list = [
        "公开性边界：数据覆盖公开公示的招投标与采购记录；非公开邀请招标、单一来源线下议价及涉密项目不在公开平台公示范围内，公开公告亦存在一定发布时滞。",
        "金额与空值口径：金额汇总基于已披露预算/中标价的公告计算，用于刻画单笔体量分布与披露规模；未披露字段标注为“-”，经核查确认的零值标注为“0”。",
        "重复与多阶段公告：同一项目常伴随跨平台转载、更正变更及多阶段公示，系统已自动去重并拦截异常周期信号；商务推进前建议结合客户最新预算节奏复核。",
        "适用场景：报告结论服务于商务机会研判、供应链评估与合规风险初筛；关联线索按公开股权及招采事实客观呈现，涉及合规事项请结合招投标原件与法规条款进一步核验。",
    ]
    if has_truncation:
        attention_list.insert(
            1,
            "采样边界提示：趋势总量与分布结构取自上游全量历史统计，明细台账展示当前分页采集的近期样本；如需调取更长周期全量明细，可按需扩大历史明细采样范围。",
        )

    return {
        "data_scope": data_scope_text,
        "reference_basis": reference_basis_text,
        "attention_points": attention_list,
        "attention_text": " ".join(f"{i}. {pt}" for i, pt in enumerate(attention_list, start=1)),
    }


def build_ai_opportunity_analysis(
    *,
    subject_name: str,
    dual_profiles: Mapping[str, Any],
    potentials: Sequence[Mapping[str, Any]],
    purchases: Sequence[Mapping[str, Any]],
    planned_projects: Sequence[Mapping[str, Any]],
    forensics: Mapping[str, Any],
    hygiene: Mapping[str, Any],
    search_mode: bool,
    dry_run: bool,
    external_ai_override: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Synthesize AI-grade opportunity analysis: filter distorted predictions, fuse multi-signal evidence,
    and output prioritized commercial plays + distortion/trap warnings.
    """
    t_prof = dual_profiles.get("tender_profile") or {}
    w_prof = dual_profiles.get("win_profile") or {}

    valid_potentials = [p for p in potentials if not p.get("is_distorted")]
    distorted_potentials = [p for p in potentials if p.get("is_distorted")]
    active_purchases = [r for r in purchases if not r.get("is_expired")]
    expired_purchases = [r for r in purchases if r.get("is_expired")]

    # Map forensic warnings by entity name so opportunity recommendations account for compliance/risk!
    risk_by_entity: Dict[str, List[str]] = {}
    for lnk in (forensics.get("buyer_winner_links") or []):
        if isinstance(lnk, Mapping):
            b = normalize_entity_key(lnk.get("buyer"))
            if b:
                risk_by_entity.setdefault(b, []).append(f"招中标存在{lnk.get('link_type', '股权/人员关联')}（内部倾斜度较高）")
    for prof in (forensics.get("probed_profiles") or []):
        if isinstance(prof, Mapping):
            rf = str(prof.get("risk_flags") or "")
            if rf and rf not in ("-", "未见高危失信", "无", "低风险"):
                ek = normalize_entity_key(prof.get("name"))
                if ek:
                    risk_by_entity.setdefault(ek, []).append(f"风控提示：{rf[:40]}")

    # 1. Data distortion warnings (explicitly preventing bad predictions from duplicate/abnormal data)
    distortion_warnings: List[str] = []
    rejected_or_downgraded: List[Dict[str, str]] = []
    if distorted_potentials:
        distortion_warnings.append(
            f"在原始周期复购池中识别出 {len(distorted_potentials)} 条疑似受重复转载/同日多标段/更正公告干扰的失真预测"
            "（如招标间隔为 0 天或近 3 次日期高度重叠），已将其自动降级并移出高优商机，避免基于伪高频周期做出错误拜访决策。"
        )
        for dp in distorted_potentials[:8]:
            rejected_or_downgraded.append({
                "目标主体/标题": str(dp.get("enterprise") or "-"),
                "来源": str(dp.get("source_tag") or "周期预测"),
                "原始预测": f"周期 {dp.get('cycle_label', '-')}｜预测 {dp.get('next_purchase_date', '-')}",
                "异常与失真原因": str(dp.get("anomaly_note") or "重复公告或异常超短周期导致预测失真"),
                "处理结论": "已排除出高优推荐，需人工回看原始公告核实真实采购节奏",
            })
    if expired_purchases:
        max_exp = max(int(x.get("expired_days") or 0) for x in expired_purchases)
        distortion_warnings.append(
            f"直采需求检索返回 {len(expired_purchases)} 条已超过报名截止日的陈旧记录（最长已过期 {max_exp} 天），"
            "已从当前可执行商机中剔除，仅保留作为历史采购品目参考，避免销售团队跟进失效线索。"
        )
        for ep in expired_purchases[:4]:
            rejected_or_downgraded.append({
                "目标主体/标题": str(ep.get("title") or "-")[:56],
                "来源": str(ep.get("source_tag") or "直采需求"),
                "原始预测": f"状态：{ep.get('end_date', '-')}",
                "异常与失真原因": f"直采报名已截止（{ep.get('validity_status', '已过期')}），已无当前投标时效",
                "处理结论": "移出活跃线索池，仅作历史需求参考",
            })
    if int(hygiene.get("lifecycle_grouped") or 0) > 0 or int(hygiene.get("dedup_removed") or 0) > 0:
        distortion_warnings.append(
            f"明细层检出重复公告 {hygiene.get('dedup_removed', 0)} 条及同项目多阶段公告 {hygiene.get('lifecycle_grouped', 0)} 条，"
            "复购推算已先按唯一项目与 14 天发标波次归并，避免将单项目的招标/更正/中标误判为连续复购。"
        )
    if not distortion_warnings:
        distortion_warnings.append("本批商机数据经重复公告、异常间隔与时效性校验，未检出明显导致周期预测失真的异常记录。")

    # 2. Multi-signal AI Priority Opportunities (fusing planned projects, valid cycles, active purchases, and dual portraits)
    priority_cards: List[Dict[str, str]] = []

    # Signal A: Active direct purchases (immediate executable RFQs)
    for ap in active_purchases[:3]:
        priority_cards.append({
            "优先级": "P0 立即跟进",
            "机会主题": f"在期企业直采：{str(ap.get('title') or '-')[:38]}",
            "目标对象": str(ap.get("purchaser") if ap.get("purchaser") not in (None, "", "-") else ap.get("address") or "-"),
            "信号来源": "在期企业直采（时效核验有效）",
            "可信度": "高可信",
            "需求动因与证据链": f"明确采购产品「{ap.get('products', '-')}」，数量 {ap.get('quantity', '-')}，当前截止状态：{ap.get('end_date', '-')}。",
            "AI 切入策略与建议": "直采询比价决策链条短，建议 48 小时内核对交付地区与规格参数，快速提交标准化报价单与现货/交期承诺。",
            "风险与排雷提示": "报价前确认采购方主体资质及账期条件，核实是否已提前锁定备选供应商。",
        })

    # Signal B: Planned projects (3–9 month leading pipeline)
    if planned_projects:
        top_pp = planned_projects[0]
        uniq_titles = list(dict.fromkeys(str(p.get("title") or "-")[:28] for p in planned_projects if str(p.get("title") or "").strip()))
        pp_titles = "、".join(uniq_titles[:2]) or "-"
        dev_list = list(dict.fromkeys(str(p.get("devices") or "").strip() for p in planned_projects if p.get("devices") not in (None, "", "-")))
        dev_txt = f"；明确涉及待采设备：{'、'.join(dev_list[:2])[:45]}" if dev_list else ""
        priority_cards.append({
            "优先级": "P0 前置卡位",
            "机会主题": f"拟建审批前置采购窗口（共 {len(planned_projects)} 项）",
            "目标对象": f"{subject_name}（{top_pp.get('region', '-')}等建设地）",
            "信号来源": "拟建项目审批前置信号（领先招标 3–9 个月）",
            "可信度": "高可信",
            "需求动因与证据链": f"监测到「{pp_titles}」等拟建/审批项目{dev_txt}，处于招标技术规格书编制前的关键前置期。",
            "AI 切入策略与建议": "拟建阶段切入竞争壁垒最高、价格战最轻；建议提前对接项目业主技术部门或设计院，开展方案交流并推动核心参数入围技术规格书。",
            "风险与排雷提示": "拟建审批可能存在多轮备案与建设延期，需跟踪环评/施工许可节点确认实际发标时间。",
        })

    # Signal C: Verified (non-distorted) periodic repeat opportunities
    for vp in valid_potentials[:4]:
        ek = normalize_entity_key(vp.get("enterprise"))
        ent_risks = risk_by_entity.get(ek, [])
        prio = "P1 重点培育" if "高可信" in str(vp.get("credibility") or "") and not ent_risks else "P2 审慎跟进"
        risk_tip = "；".join(ent_risks) if ent_risks else (
            str(vp.get("anomaly_note")) if vp.get("anomaly_flags") else "提前核验历史中标供应商黏性与采购方当前年度预算。"
        )
        priority_cards.append({
            "优先级": prio,
            "机会主题": f"周期复购机会：{str(vp.get('subject_matter') or '-')[:32]}",
            "目标对象": str(vp.get("enterprise") or "-"),
            "信号来源": str(vp.get("source_tag") or "周期复购"),
            "可信度": str(vp.get("credibility") or "中可信"),
            "需求动因与证据链": (
                f"经异常与重复公告排雷后，该甲方保持 {vp.get('cycle_label', '-')} 采购节奏（历史 {vp.get('bidding_count', '-')} 次，"
                f"近 3 次：{vp.get('recent_3_dates', '-')}），推算下轮窗口约 {vp.get('next_purchase_date', '-')}，最近披露规模 {vp.get('latest_amount', '-')}。"
            ),
            "AI 切入策略与建议": (
                f"建议在推算窗口（{vp.get('next_purchase_date', '-')}）前 60–90 天完成供应商入库与样机/资质预审，"
                "重点对标上轮公告技术条款寻找性价比或交付期差异化切入点。"
            ),
            "风险与排雷提示": risk_tip,
        })

    # Signal D: Tender-Portrait driven supplier-entry opportunity (selling TO the subject as buyer)
    if not search_mode and t_prof.get("has_data"):
        t_subj = t_prof.get("subject_conc") or {}
        t_det = t_prof.get("detail_stats") or {}
        top_cats = "、".join((t_subj.get("top_names") or [])[:3]) or "其公开招标核心品目"
        agent_hint = f"（高频合作代理：{t_det['top_agents'][0]['代理机构']}）" if t_det.get("top_agents") else ""
        cr3_p = t_det.get("partner_cr3_pct")
        conc_tip = (
            f"现有样本供应商 CR3 达 {cr3_p:.1f}%，存量绑定较紧，建议以备选二供或降本替代方案切入。"
            if cr3_p is not None and cr3_p >= 60
            else "当前供应商格局相对开放，适合围绕其年度框架集采直接开展技术与商务准入。"
        )
        priority_cards.append({
            "优先级": "P1 供应切入",
            "机会主题": f"面向甲方核心采购品目的供应链切入：{top_cats[:28]}",
            "目标对象": subject_name,
            "信号来源": "招标画像（甲方需求拆解）",
            "可信度": "高可信（基于全量招标统计）",
            "需求动因与证据链": f"招标画像显示「{subject_name}」在「{top_cats}」存在持续采购需求，招标节奏呈「{t_det.get('rhythm', '-')}」特征{agent_hint}。",
            "AI 切入策略与建议": f"围绕「{top_cats}」准备行业标杆案例与成本测算方案，提前对接其采购中心及高频招标代理机构进入合格供应商名录。",
            "风险与排雷提示": conc_tip,
        })

    # Signal E: Win-Portrait driven ecosystem / co-bidding / benchmarking opportunity
    if not search_mode and w_prof.get("has_data"):
        w_subj = w_prof.get("subject_conc") or {}
        w_area = w_prof.get("area_conc") or {}
        w_det = w_prof.get("detail_stats") or {}
        top_wins = "、".join((w_subj.get("top_names") or [])[:3]) or "主力中标领域"
        top_regs = "、".join((w_area.get("top_names") or [])[:3]) or "核心区域"
        top_cust = w_det["top_partners"][0]["名称"] if w_det.get("top_partners") else "其核心行业甲方"
        priority_cards.append({
            "优先级": "P1 生态/配套",
            "机会主题": f"围绕中标主力标段的配套分包与联合体协同（{top_wins[:22]}）",
            "目标对象": f"{subject_name} 及其核心客户生态（如 {top_cust[:18]}）",
            "信号来源": "中标画像（乙方业务版图拆解）",
            "可信度": "高可信（基于全量中标统计）",
            "需求动因与证据链": f"中标画像显示企业在「{top_regs}」的「{top_wins}」具备显著交付优势，大额中标后通常会衍生子系统采购、本地化施工/维保及二期扩容需求。",
            "AI 切入策略与建议": "若属上游器件/分包伙伴，可在其中标公示后 15–30 天内切入项目履约配套采购；若属同业竞对，建议避开其核心大本营正面硬拼，转向其覆盖薄弱区域或新兴细分场景突破。",
            "风险与排雷提示": "若涉及 L4 提示的集团内关联单位中标项目，外部供应商直接替代空间有限，需优先评估市场化外部甲方。",
        })

    # 3. Synthesize Executive Judgment
    j_parts: List[str] = []
    if distorted_potentials or expired_purchases:
        j_parts.append(
            f"经异常与重复数据排雷，本次共拦截 {len(distorted_potentials)} 条失真周期预测"
            + (f"与 {len(expired_purchases)} 条已过期直采线索" if expired_purchases else "")
            + "，有效避免因同日多标段或陈旧公告引发的误判。"
        )
    if valid_potentials or active_purchases or planned_projects:
        j_parts.append(
            f"当前筛选出实质可跟进信号：拟建前置项目 {len(planned_projects)} 项、有效在期直采 {len(active_purchases)} 条、"
            f"经排雷可信的周期复购甲方 {len(valid_potentials)} 家。"
        )
    else:
        j_parts.append("外部周期复购池与在期直采线索中暂未命中高可信近期直接商机，商业切入应以目标企业自身的招标画像需求、拟建项目前置窗口与中标生态配套为主轴。")
    j_parts.append(f"综合双侧画像（{dual_profiles.get('dual_role_type', '-')}），建议按下方分级机会清单优先推进 P0/P1 切入动作，并结合人工核实预算落地进度。")

    result: Dict[str, Any] = {
        "analysis_mode": "多因子智能研判（含异常数据排雷）",
        "executive_judgment": "".join(j_parts),
        "data_distortion_warnings": distortion_warnings,
        "priority_opportunities": priority_cards,
        "rejected_or_downgraded": rejected_or_downgraded,
        "stats": {
            "raw_potential_count": len(potentials),
            "valid_potential_count": len(valid_potentials),
            "distorted_potential_count": len(distorted_potentials),
            "active_purchase_count": len(active_purchases),
            "expired_purchase_count": len(expired_purchases),
            "planned_pipeline_count": len(planned_projects),
            "priority_card_count": len(priority_cards),
        },
    }

    # Allow host AI agent deep reasoning override (via build_deliverables.py --insights)
    if isinstance(external_ai_override, Mapping) and external_ai_override:
        result["analysis_mode"] = "AI 深度语义研判（已审校注入）"
        if external_ai_override.get("executive_judgment"):
            result["executive_judgment"] = str(external_ai_override["executive_judgment"]).strip()
        if isinstance(external_ai_override.get("data_distortion_warnings"), list) and external_ai_override["data_distortion_warnings"]:
            result["data_distortion_warnings"] = [str(x).strip() for x in external_ai_override["data_distortion_warnings"] if str(x).strip()]
        if isinstance(external_ai_override.get("priority_opportunities"), list) and external_ai_override["priority_opportunities"]:
            result["priority_opportunities"] = [dict(x) for x in external_ai_override["priority_opportunities"] if isinstance(x, Mapping)]
        if isinstance(external_ai_override.get("rejected_or_downgraded"), list) and external_ai_override["rejected_or_downgraded"]:
            result["rejected_or_downgraded"] = [dict(x) for x in external_ai_override["rejected_or_downgraded"] if isinstance(x, Mapping)]

    return result


def build_bidding_opportunity_model(
    payload: Mapping[str, Any],
    *,
    potential_raw: Any = None,
    purchase_raw: Any = None,
    detail_map: Optional[Mapping[str, Any]] = None,
    search_mode: bool = False,
    dry_run: bool = False,
    mode: str = "auto",
    enabled_modules: Optional[Mapping[str, bool]] = None,
) -> Dict[str, Any]:
    """Assemble enriched dual-portrait & AI opportunity model consumed by all deliverables."""
    subject = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    data_source = payload.get("data_source") or {}
    subject_name = _display(subject.get("enterprise") or subject.get("match_raw") or "招投标市场")

    ds_enabled = data_source.get("enabled_modules") if isinstance(data_source.get("enabled_modules"), Mapping) else {}
    raw_enabled = dict(ds_enabled)
    if isinstance(enabled_modules, Mapping):
        raw_enabled.update({k: bool(v) for k, v in enabled_modules.items()})

    default_pot = True if (dry_run and not search_mode) else (potential_raw is not None)
    default_pur = True if (dry_run and not search_mode) else (purchase_raw is not None)
    potential_enabled = bool(raw_enabled.get("potential_enabled", raw_enabled.get("opportunities_enabled", default_pot)))
    purchase_enabled = bool(raw_enabled.get("purchase_enabled", raw_enabled.get("opportunities_enabled", default_pur)))
    opportunities_enabled = potential_enabled or purchase_enabled

    forensics_existing = core.get("bidding_forensics")
    default_deep = (
        bool(forensics_existing.get("deep_probe_enabled"))
        if isinstance(forensics_existing, Mapping) and "deep_probe_enabled" in forensics_existing
        else True
    )
    deep_probe_enabled = bool(raw_enabled.get("deep_probe_enabled", default_deep))
    resolved_enabled = {
        "opportunities_enabled": opportunities_enabled,
        "potential_enabled": potential_enabled,
        "purchase_enabled": purchase_enabled,
        "deep_probe_enabled": deep_probe_enabled,
    }

    notices = _normalize_notices(core)
    planned_projects = [
        {
            "title": _display(r.get("项目名称")),
            "region": _display(r.get("建设地点")),
            "publish_time": _display(r.get("发布时间")),
            "approval_time": _display(r.get("评审时间")),
            "devices": _display(r.get("待采设备")),
            "content": _display(r.get("项目内容")),
        }
        for r in (core.get("planned_records") or [])
        if isinstance(r, dict)
    ]

    dry_potentials: List[Dict[str, Any]] = []
    dry_purchases: List[Dict[str, Any]] = []
    if dry_run and not search_mode and (potential_enabled or purchase_enabled):
        dry_potentials, dry_purchases = _build_dry_run_opportunities(subject_name, core)

    if potential_enabled:
        l3_potentials = [] if dry_run else _synthesize_l3_repeat_opportunities(core.get("raw_bidding_items") or [], subject_name)
        mcp_potentials = normalize_potential_opportunities(potential_raw, detail_map) if potential_raw is not None else []
        if dry_run and not mcp_potentials:
            potential_opportunities = dry_potentials
        else:
            seen_pot: set[Tuple[str, str]] = set()
            merged_pot: List[Dict[str, Any]] = []
            for row in l3_potentials + mcp_potentials:
                sig = (normalize_entity_key(row.get("enterprise")), normalize_entity_key(row.get("subject_matter")))
                if sig in seen_pot:
                    continue
                seen_pot.add(sig)
                merged_pot.append(row)
            merged_pot.sort(key=lambda x: (1 if x.get("is_distorted") else 0, x.get("index", 999)))
            for idx_p, row in enumerate(merged_pot, start=1):
                row["index"] = idx_p
            potential_opportunities = merged_pot
    else:
        potential_opportunities = []

    if purchase_enabled:
        if purchase_raw is not None:
            purchase_leads = normalize_purchase_leads(purchase_raw, detail_map)
        elif dry_run and not search_mode:
            purchase_leads = dry_purchases
        else:
            purchase_leads = []
    else:
        purchase_leads = []

    buyer_counter: Dict[str, Dict[str, Any]] = {}
    for n in notices:
        b = n.get("buyer")
        if b and b != "-":
            entry = buyer_counter.setdefault(b, {"name": b, "appearances": 0, "latest_date": "-", "regions": [], "in_notices": True})
            entry["appearances"] += 1
            entry["in_notices"] = True
            if n.get("publish_date") and n["publish_date"] != "-" and (entry["latest_date"] == "-" or n["publish_date"] > entry["latest_date"]):
                entry["latest_date"] = n["publish_date"]
            reg = n.get("region_province")
            if reg and reg != "未标注地区" and reg not in entry["regions"]:
                entry["regions"].append(reg)
    for row in (core.get("customer_top") or []):
        if isinstance(row, dict):
            cname = _text(row.get("客户/采购方"))
            if cname and cname != "-":
                cnt = int(row.get("出现次数") or 0)
                if cname in buyer_counter:
                    buyer_counter[cname]["appearances"] = max(buyer_counter[cname]["appearances"], cnt)
                else:
                    buyer_counter[cname] = {"name": cname, "appearances": cnt, "latest_date": "-", "regions": [], "in_notices": False}
    if not buyer_counter:
        for p in potential_opportunities:
            if p.get("is_distorted"):
                continue
            ename = p.get("enterprise")
            if ename and ename != "-":
                entry = buyer_counter.setdefault(ename, {"name": ename, "appearances": 0, "latest_date": "-", "regions": [], "in_notices": False})
                entry["appearances"] = max(entry["appearances"], int(p.get("bidding_count") or 0) if str(p.get("bidding_count")).isdigit() else entry["appearances"])

    buyer_summary = [
        {
            "name": v["name"],
            "appearances": v["appearances"],
            "latest_date": v["latest_date"],
            "regions": "、".join(v["regions"][:3]) if v["regions"] else "-",
        }
        for v in sorted(buyer_counter.values(), key=lambda x: (-x["appearances"], x["name"]))
    ]

    subject_dist = _dist_from_core(core.get("win_subject") or core.get("tender_subject") or core.get("proc_product"))
    if not subject_dist:
        subject_dist = _count_dist(n.get("role_or_project_type", "") for n in notices if n.get("record_kind") == "市场公告")

    region_dist = _dist_from_core(core.get("win_area") or core.get("tender_area") or core.get("proc_area"))
    if not region_dist:
        region_dist = _count_dist(n.get("region_province", "") for n in notices)

    amount_or_type_dist = _dist_from_core(core.get("win_amount") or core.get("info_type_dist") or core.get("role_dist"))
    if not amount_or_type_dist:
        amount_or_type_dist = _count_dist(n.get("info_type", "") for n in notices)

    trend_series: List[Dict[str, Any]] = []
    win_t = {str(r.get("年份")): int(r.get("数量") or 0) for r in (core.get("win_trend") or []) if isinstance(r, dict) and r.get("年份")}
    ten_t = {str(r.get("年份")): int(r.get("数量") or 0) for r in (core.get("tender_trend") or []) if isinstance(r, dict) and r.get("年份")}
    if win_t or ten_t:
        years = sorted(set(win_t) | set(ten_t))
        for y in years:
            trend_series.append({"period": y, "win_count": win_t.get(y, 0), "tender_count": ten_t.get(y, 0)})
    else:
        month_counts: Dict[str, int] = {}
        for n in notices:
            pdate = str(n.get("publish_date") or "")
            if len(pdate) >= 7 and pdate[:4].isdigit():
                ym = pdate[:7]
                month_counts[ym] = month_counts.get(ym, 0) + 1
        for ym in sorted(month_counts)[-12:]:
            trend_series.append({"period": ym, "notice_count": month_counts[ym]})

    notice_amounts = [
        n["amount_wan"]
        for n in notices
        if isinstance(n.get("amount_wan"), (int, float)) and not n.get("lifecycle_duplicate")
    ]
    total_amt_wan = sum(notice_amounts) if notice_amounts else None
    amt_display = f"{total_amt_wan:,.2f} 万元" if total_amt_wan is not None else "样本未披露金额"

    resolved_mode = mode if mode != "auto" else ("market" if search_mode else ("opportunity" if potential_opportunities or purchase_leads else "enterprise"))

    raw_pag = data_source.get("pagination")
    pagination_list: List[Dict[str, Any]] = []
    if isinstance(raw_pag, Mapping):
        for label, info in raw_pag.items():
            if not isinstance(info, Mapping):
                pagination_list.append({"product": _text(label) or "-"})
                continue
            exhausted = info.get("source_exhausted")
            cov_status = info.get("coverage_status")
            if not cov_status and isinstance(exhausted, bool):
                cov_status = "已完整采集" if exhausted else "未完整采集"
            pagination_list.append({
                "product": _text(info.get("product") or label) or "-",
                "total": info.get("upstream_total") if info.get("upstream_total") is not None else info.get("total", "-"),
                "pages_fetched": info.get("pages_fetched", "-"),
                "fetched": info.get("rows_scanned") if info.get("rows_scanned") is not None else info.get("rows_fetched", info.get("fetched", "-")),
                "omitted": info.get("remaining_rows") if info.get("remaining_rows") is not None else info.get("unfetched_rows", info.get("omitted", "-")),
                "coverage_status": _text(cov_status) or "-",
                "stop_reason": _text(info.get("stop_reason")) or "-",
            })
    elif isinstance(raw_pag, list):
        for item in raw_pag:
            if isinstance(item, Mapping):
                pagination_list.append(dict(item))
            elif item not in (None, ""):
                pagination_list.append({"product": _text(item) or "-"})

    forensics = core.get("bidding_forensics")
    if not isinstance(forensics, Mapping):
        forensics = build_bidding_forensics(
            core.get("raw_bidding_items") or [],
            subject_name=subject_name,
            search_mode=search_mode,
            dry_run=dry_run,
        )

    # Dual portraits (招标画像 + 中标画像)
    dual_profiles = core.get("bidding_profiles")
    if not isinstance(dual_profiles, Mapping):
        generated = str(data_source.get("generated_at") or "")
        as_of_year = int(generated[:4]) if len(generated) >= 4 and generated[:4].isdigit() else dt.datetime.now().year
        dual_profiles = build_dual_bidding_profiles(
            core,
            subject_name=subject_name,
            as_of_year=as_of_year,
            search_mode=search_mode,
        )

    hygiene = dict(data_source.get("data_hygiene") or {})
    caliber_formal = build_formal_caliber_spec(
        payload,
        subject_name=subject_name,
        notices=notices,
        pagination_list=pagination_list,
        enabled_modules=resolved_enabled,
        search_mode=search_mode,
        dry_run=dry_run,
    )
    methodology_note = (
        f"数据范围：{caliber_formal['data_scope']} "
        f"参考依据：{caliber_formal['reference_basis']} "
        f"需要注意的点：{caliber_formal['attention_text']}"
    )

    ai_override = core.get("ai_opportunity_override") if isinstance(core.get("ai_opportunity_override"), Mapping) else None
    ai_opportunity_analysis = (
        build_ai_opportunity_analysis(
            subject_name=subject_name,
            dual_profiles=dual_profiles,
            potentials=potential_opportunities,
            purchases=purchase_leads,
            planned_projects=planned_projects,
            forensics=forensics,
            hygiene=hygiene,
            search_mode=search_mode,
            dry_run=dry_run,
            external_ai_override=ai_override,
        )
        if opportunities_enabled
        else {}
    )

    active_pur_cnt = sum(1 for r in purchase_leads if not r.get("is_expired"))
    valid_pot_cnt = sum(1 for p in potential_opportunities if not p.get("is_distorted"))

    return {
        "mode": resolved_mode,
        "subject_name": subject_name,
        "methodology_note": methodology_note,
        "caliber_formal": caliber_formal,
        "enabled_modules": resolved_enabled,
        "derived_product_keywords": list(subject.get("derived_product_keywords") or []),
        "data_hygiene": hygiene,
        "dual_profiles": dict(dual_profiles),
        "ai_opportunity_analysis": ai_opportunity_analysis,
        "kpis": {
            "notice_count": len(notices),
            "planned_count": len(planned_projects),
            "potential_count": len(potential_opportunities),
            "valid_potential_count": valid_pot_cnt,
            "distorted_potential_count": len(potential_opportunities) - valid_pot_cnt,
            "purchase_count": len(purchase_leads),
            "active_purchase_count": active_pur_cnt,
            "expired_purchase_count": len(purchase_leads) - active_pur_cnt,
            "buyer_count": len(buyer_summary),
            "region_count": len(region_dist),
            "amount_disclosed_count": len(notice_amounts),
            "visible_amount_wan": round(total_amt_wan, 2) if total_amt_wan is not None else None,
            "visible_amount_display": amt_display,
        },
        "potential_opportunities": potential_opportunities,
        "purchase_leads": purchase_leads,
        "notice_records": notices,
        "planned_projects": planned_projects,
        "buyer_summary": buyer_summary,
        "subject_distribution": subject_dist,
        "region_distribution": region_dist,
        "amount_or_type_distribution": amount_or_type_dist,
        "trend_series": trend_series,
        "pagination_caliber": pagination_list,
        "forensics": dict(forensics),
    }
