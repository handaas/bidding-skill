#!/usr/bin/env python3
"""Domain data model for bidding opportunity mining & CRM deliverables."""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from bidding_forensics import build_bidding_forensics
from bidding_hygiene import format_cycle_interval, normalize_date_str, normalize_entity_key, parse_clean_amount_wan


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
    """Normalize `bid_bigdata_potential_opportunities` response rows."""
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
        avg_vol_disp = f"{avg_vol_wan:,.2f} 万元" if avg_vol_wan is not None else (_display(avg_vol_raw) if avg_vol_raw not in (0, 0.0, "0", "0.0") else "-")
        out.append({
            "index": idx,
            "enterprise": _display(item.get("name")),
            "name_id": _text(item.get("nameId")),
            "project_type": _display(item.get("projectType")),
            "subject_matter": _display(item.get("subjectMatter"), limit=120),
            "cycle_label": cycle_label,
            "bidding_interval_month": round(float(months), 2) if isinstance(months, (int, float)) else None,
            "next_purchase_date": _display(item.get("nextPurchaseDate")),
            "recent_3_dates": recent_str or "-",
            "bidding_count": item.get("biddingCount") if item.get("biddingCount") is not None else "-",
            "avg_total_volume": avg_vol_disp,
            "latest_amount": latest_amt_disp,
            "latest_amount_wan": latest_amt_wan,
            "latest_title": _display(item.get("latestBiddingTitle"), limit=120),
            "latest_time": _display(item.get("latestBiddingTime")),
            "latest_annc_id": annc_id or "-",
            "contact_hint": contact_hint,
            "follow_status": "待核实",
            "source_tag": "MCP同品类周期甲方",
        })
    return out


def _synthesize_l3_repeat_opportunities(
    raw_items: Iterable[Any],
    subject_name: str,
) -> List[Dict[str, Any]]:
    """Derive repeat-purchase opportunity leads directly from the enterprise/market's own history."""
    by_buyer: Dict[str, List[Dict[str, Any]]] = {}
    subj_key = normalize_entity_key(subject_name)
    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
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
        distinct_dates = sorted({dt.date.fromisoformat(e["date"]) for e in entries})
        if len(distinct_dates) < 2:
            continue
        gaps = [(distinct_dates[i] - distinct_dates[i - 1]).days for i in range(1, len(distinct_dates))]
        avg_days = max(1, round(sum(gaps) / len(gaps)))
        # Exclude same-project multi-lot notices posted within 15 days as repeat-purchase cycles
        if avg_days < 15:
            continue
        avg_months = round(avg_days / 30.0, 1)
        next_dt = (distinct_dates[-1] + dt.timedelta(days=avg_days)).isoformat()
        recent3 = "、".join(d.isoformat() for d in distinct_dates[-3:])
        amts = [e["amount_wan"] for e in entries if isinstance(e.get("amount_wan"), (int, float))]
        avg_vol = f"{(sum(amts) / len(amts)):,.2f} 万元" if amts else "-"
        latest = entries[-1]
        latest_amt = f"{latest['amount_wan']:,.2f} 万元" if isinstance(latest.get("amount_wan"), (int, float)) else "-"
        subj_pool = [e["subject"] for e in entries if e["subject"] and e["subject"] != "-"]
        top_subj = "、".join(dict.fromkeys(subj_pool[:3])) or "-"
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
            "bidding_count": len(entries),
            "avg_total_volume": avg_vol,
            "latest_amount": latest_amt,
            "latest_amount_wan": latest["amount_wan"],
            "latest_title": latest["title"],
            "latest_time": latest["date"],
            "latest_annc_id": latest["annc_id"],
            "contact_hint": "-",
            "follow_status": "待核实",
            "source_tag": "L3历史复购推算",
        })
    out.sort(key=lambda x: (-int(x.get("bidding_count") or 0), x.get("next_purchase_date") or "9999"))
    for idx, row in enumerate(out, start=1):
        row["index"] = idx
    return out


def normalize_purchase_leads(
    raw: Any,
    detail_map: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Normalize `bid_bigdata_purchase_search` rows."""
    detail_map = detail_map or {}
    out: List[Dict[str, Any]] = []
    for idx, item in enumerate(_first_list(raw), start=1):
        if not isinstance(item, dict):
            continue
        pid = _text(item.get("purchaseId"))
        detail = detail_map.get(pid) if pid else None
        purchaser = "-"
        delivery_region = "-"
        page_summary = "-"
        detail_end = ""
        if isinstance(detail, dict):
            purchaser = _display(detail.get("purchaser") or detail.get("enterpriseName") or detail.get("buyer"))
            delivery_region = _display(detail.get("deliveryRegion"))
            page_summary = _display(detail.get("pageContent") or detail.get("materialInfo"), limit=160)
            detail_end_raw = detail.get("endDate") or detail.get("deadline")
            if detail_end_raw not in (None, "", "-"):
                detail_end, _ = normalize_date_str(detail_end_raw, allow_countdown=True)
        qty = _text(item.get("quantity"))
        unit = _text(item.get("unit"))
        qty_display = f"{qty} {unit}".strip() if qty else "-"
        pub_disp, _ = normalize_date_str(item.get("publishDate"))
        end_disp = item.get("_end_date_display") or detail_end
        if not end_disp or end_disp == "-":
            end_disp, _ = normalize_date_str(item.get("endDate"), allow_countdown=True)
        elif detail_end and detail_end != "-" and detail_end != end_disp and re.match(r"^\d{4}-\d{2}-\d{2}", detail_end):
            end_disp = f"{detail_end}（{end_disp}）" if ("剩余" in end_disp or "已截止" in end_disp) else detail_end
        out.append({
            "index": idx,
            "purchase_id": pid or "-",
            "title": _display(item.get("title"), limit=140),
            "products": _display(item.get("productNameList"), limit=120),
            "address": _display(item.get("purchaseAddress")),
            "quantity": qty_display,
            "publish_date": pub_disp,
            "end_date": end_disp or "-",
            "purchaser": purchaser,
            "delivery_region": delivery_region,
            "page_summary": page_summary,
            "follow_status": "待核实",
            "source_tag": _text(item.get("_matched_keyword")) and f"MCP直采({item.get('_matched_keyword')})" or "MCP实采",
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
        ("工程/信息化", "智慧场站信息化运维及设备续保", "每 12 个月", 12, "2026-Q2", "2023-05、2024-05、2025-05", 6, "380.00 万元", "420.00 万元"),
        ("设备采购", "低压配电及智能监控设备集采", "每 18 个月", 18, "2026-Q3", "2022-09、2024-03、2025-09", 4, "245.00 万元", "260.50 万元"),
        ("服务运维", "年度弱电系统维保与安全巡检", "每 12 个月", 12, "2026-Q1", "2023-02、2024-02、2025-02", 5, "158.00 万元", "165.00 万元"),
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
            "latest_time": "2025-05-18",
            "latest_annc_id": "-",
            "contact_hint": "-",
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
            "publish_date": "2025-06-01",
            "end_date": "2025-06-20",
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
        notices.append({
            "index": idx,
            "record_kind": "市场公告",
            "title": title,
            "info_type": _display(row.get("公告类型")),
            "role_or_project_type": _display(row.get("项目类型")),
            "region": region,
            "region_province": _extract_province(region),
            "amount_display": amt_disp,
            "amount_wan": parse_amount_wan(amt_disp),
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
        notices.append({
            "index": idx,
            "record_kind": "企业参与公告",
            "title": title,
            "info_type": _display(row.get("公告类型")),
            "role_or_project_type": _display(row.get("招投标角色")),
            "region": region,
            "region_province": _extract_province(region),
            "amount_display": amt_disp,
            "amount_wan": parse_amount_wan(amt_disp),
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
        {
            "name": k,
            "value": v,
            "share": f"{(v / total * 100):.1f}%" if total else "-",
        }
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
    """Assemble enriched opportunity model consumed by Excel CRM, HTML Radar & Brief."""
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
    for row in (core.get("customer_top") or []):
        if isinstance(row, dict):
            cname = _text(row.get("客户/采购方"))
            if cname and cname != "-":
                cnt = int(row.get("出现次数") or 0)
                buyer_counter[cname] = {"name": cname, "appearances": cnt, "latest_date": "-", "regions": []}
    for n in notices:
        b = n.get("buyer")
        if b and b != "-":
            entry = buyer_counter.setdefault(b, {"name": b, "appearances": 0, "latest_date": "-", "regions": []})
            entry["appearances"] += 1
            if n.get("publish_date") and n["publish_date"] != "-" and (entry["latest_date"] == "-" or n["publish_date"] > entry["latest_date"]):
                entry["latest_date"] = n["publish_date"]
            reg = n.get("region_province")
            if reg and reg != "未标注地区" and reg not in entry["regions"]:
                entry["regions"].append(reg)
    for p in potential_opportunities:
        ename = p.get("enterprise")
        if ename and ename != "-":
            entry = buyer_counter.setdefault(ename, {"name": ename, "appearances": 0, "latest_date": "-", "regions": []})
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

    notice_amounts = [n["amount_wan"] for n in notices if isinstance(n.get("amount_wan"), (int, float))]
    total_amt_wan = sum(notice_amounts) if notice_amounts else None
    amt_display = f"{total_amt_wan:,.2f} 万元" if total_amt_wan is not None else "样本未披露金额"

    resolved_mode = mode if mode != "auto" else ("market" if search_mode else ("opportunity" if potential_opportunities or purchase_leads else "enterprise"))
    methodology_note = (
        "本工作台整合企业中标/招标/采购统计、公开招投标与拟建公告明细"
        + ("，并融合定期复购潜在商机与企业直采需求检索" if (potential_opportunities or purchase_leads) else "")
        + "；缺失金额与字段统一标注为“-”（0 代表真实为零）；跟进状态默认“待核实”，绝不依据样本统计主观测算中标概率或采购意愿。"
    )
    if dry_run:
        methodology_note = "【样例演练】" + methodology_note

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
            pagination_list.append(
                {
                    "product": _text(info.get("product") or label) or "-",
                    "total": info.get("upstream_total") if info.get("upstream_total") is not None else info.get("total", "-"),
                    "pages_fetched": info.get("pages_fetched", "-"),
                    "fetched": info.get("rows_scanned") if info.get("rows_scanned") is not None else info.get("rows_fetched", info.get("fetched", "-")),
                    "omitted": info.get("remaining_rows") if info.get("remaining_rows") is not None else info.get("unfetched_rows", info.get("omitted", "-")),
                    "coverage_status": _text(cov_status) or "-",
                    "stop_reason": _text(info.get("stop_reason")) or "-",
                }
            )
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

    return {
        "mode": resolved_mode,
        "subject_name": subject_name,
        "methodology_note": methodology_note,
        "enabled_modules": resolved_enabled,
        "derived_product_keywords": list(subject.get("derived_product_keywords") or []),
        "data_hygiene": dict(data_source.get("data_hygiene") or {}),
        "kpis": {
            "notice_count": len(notices),
            "planned_count": len(planned_projects),
            "potential_count": len(potential_opportunities),
            "purchase_count": len(purchase_leads),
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
