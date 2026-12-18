#!/usr/bin/env python3
"""V2 Step 1 — Collect, clean, model and persist bidding intelligence to data.json.

Replaces the legacy V1 compose_report.py monolith with a focused, transparent
collection & modeling pipeline:
  1. Resolve enterprise subject (or run market-search mode).
  2. Call bidding-mcp-server tools with budget-aware pagination.
  3. Run first-step data hygiene (`bidding_hygiene.py`) to deduplicate & audit anomalies.
  4. Build dual tender/win portraits (`bidding_profiles.py`), L3+L4 forensics
     (`bidding_forensics.py` + `bidding_cross_probe.py`), and AI opportunity model
     (`opportunity_model.py`).
  5. Persist clean `data.json` (zero draft banner, zero buck-passing disclaimer).
     Optionally pass `--build` to compile all V2 deliverables in one command.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

import mcp_client
from bidding_cross_probe import enrich_bidding_details, probe_entities_equity_and_risk
from bidding_forensics import build_bidding_forensics, select_probe_targets
from bidding_hygiene import (
    clean_bidding_items,
    clean_planned_items,
    clean_potential_items,
    clean_purchase_items,
    derive_product_keywords,
    merge_case_variant_dist_rows,
    summarize_hygiene,
)
from bidding_profiles import build_dual_bidding_profiles
from bidding_scenarios import (
    _last_12_month_ranges,
    build_competitor_compare_model,
    compare_report_metrics,
    build_compliance_executive_cards,
    build_dry_run_compare_model,
    build_dry_run_market_model,
    build_market_landscape_model,
    get_scenario_meta,
    market_monthly_count_copy,
    short_company_name,
)
from common import billing_unconfirmed
from common import (
    _pagination_total,
    attach_pagination,
    call_tool_once,
    collect_detail_pages,
    json_dumps,
    paid_call_scope,
    print_json,
)
from opportunity_model import build_bidding_opportunity_model
from partitioned_pagination import collect_partitioned_pages

# Bidding MCP tools
T_FUZZY = "bid_bigdata_fuzzy_search"
T_WIN_STATS = "bid_bigdata_bid_win_stats"
T_BIDDING_INFO = "bid_bigdata_bidding_info"
T_TENDER_STATS = "bid_bigdata_tender_stats"
T_PROCUREMENT_STATS = "bid_bigdata_procurement_stats"
T_BID_SEARCH = "bid_bigdata_bid_search"
T_PLANNED = "bid_bigdata_planned_projects"
# Opportunity & detail tools (runtime-discovered via list_tools)
T_POTENTIAL = "bid_bigdata_potential_opportunities"
T_PURCHASE_SEARCH = "bid_bigdata_purchase_search"
T_BIDDING_DETAIL = "bid_bigdata_bidding_detail"
T_PURCHASE_DETAIL = "bid_bigdata_purchase_detail"
T_ENT_BASE = "bid_bigdata_enterprise_base_info"

_OPPORTUNITY_PRODUCT_MAP = {
    "potential": {"name": "潜在投标企业统计", "product_id": "66d5b7e1537c3f61d646c4d8"},
    "purchase_search": {"name": "采购信息检索", "product_id": "66d5b7e1537c3f61d646c588"},
    "bidding_detail": {"name": "招投标公告详情", "product_id": "66bf124bf134a4c21b4fc367"},
    "purchase_detail": {"name": "采购公告详情", "product_id": "66d5b7e1537c3f61d646c59a"},
}


# --------------------------------------------------------------------------- #
# Shared parsing & safe-call helpers
# --------------------------------------------------------------------------- #

def _available_tool_names() -> set[str]:
    try:
        return set(mcp_client.tool_names())
    except Exception:
        return set()


def _is_api_error(value: Any) -> bool:
    """Return True for failed MCP/tool envelopes, never for a successful empty result."""
    if value is None:
        return False
    if isinstance(value, str):
        low = value.strip().lower()
        return any(m in low for m in (
            "接口调用失败", "查询失败", "状态码：4", "状态码：5",
            "error executing tool", "validation error", "密钥错误", "鉴权失败",
        ))
    if isinstance(value, list):
        return any(_is_api_error(item) for item in value)
    if isinstance(value, dict):
        if value.get("isError") is True or value.get("is_error") is True or value.get("success") is False:
            return True
        if value.get("_error") not in (None, "", False) or value.get("error") not in (None, "", False):
            return True
        if set(value) <= {"text", "code", "status", "message", "msg"} and value.get("text"):
            return "查询数据为空" not in str(value.get("text")).strip()
        return any(_is_api_error(value.get(k)) for k in ("text", "message", "msg", "detail", "content") if k in value)
    return False


def _first_list(value: Any) -> List[Any]:
    if _is_api_error(value):
        return []
    if isinstance(value, list):
        out: List[Any] = []
        for item in value:
            if _is_api_error(item) or item in (None, "", {}, []):
                continue
            if isinstance(item, dict):
                vals = [v for k, v in item.items() if k not in {"total", "count", "code", "message", "msg"}]
                if vals and all(v in (None, "", "-", [], {}) for v in vals):
                    continue
            out.append(item)
        return out
    if isinstance(value, dict):
        for key in ("resultList", "storeList", "list", "items", "data", "records"):
            nested = value.get(key)
            if isinstance(nested, list):
                return nested
        envelope_keys = {
            "text", "message", "msg", "code", "status", "success", "total", "count",
            "pageIndex", "pageSize", "isError", "is_error", "content", "structuredContent",
            "structured_content", "_error", "error",
        }
        if set(value) <= envelope_keys:
            return []
        if value:
            return [value]
    return []


def _first_record(value: Any) -> Dict[str, Any]:
    for rec in _first_list(value):
        if isinstance(rec, dict) and not _is_api_error(rec):
            return rec
    return {}


def _text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    s = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
    s = " ".join(s.split())
    return (s[: limit - 1].rstrip() + "…") if limit and len(s) > limit else s


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_call(tool: str, arguments: Dict[str, Any]) -> Any:
    try:
        res = call_tool_once(mcp_client.call_tool, tool, arguments)
        pending = billing_unconfirmed(res)
        if pending:
            return pending
        return {"_error": "API错误", "_raw": res} if _is_api_error(res) else res
    except Exception:
        return {"_error": "调用失败"}


def _safe_total(payload: Any) -> Any:
    return payload.get("total") if isinstance(payload, dict) and not _is_api_error(payload) else None


def _failed_tools(sources: Mapping[str, Any]) -> List[str]:
    return [name for name, payload in sources.items() if _is_api_error(payload)]


def _flatten_region(value: Any) -> str:
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
            if isinstance(decoded, (dict, list)):
                return _flatten_region(decoded)
        except (ValueError, TypeError):
            pass
    if isinstance(value, dict):
        fields = ("country", "province", "city", "district", "county", "address", "value")
        vals = [value[k] for k in fields if k in value] or list(value.values())
        return " ".join(_flatten_region(v) for v in vals if v not in (None, "", [], {}))
    if isinstance(value, list):
        return " ".join(_flatten_region(v) for v in value)
    return _text(value)


def _join_list(value: Any) -> str:
    if isinstance(value, list):
        return "、".join(str(v) for v in value if v)
    return _text(value, limit=120)


def _float_amount(value: Any) -> Optional[float]:
    if value in (None, "", []):
        return None
    if isinstance(value, dict):
        value = value.get("value") or value.get("amount")
    try:
        f = float(str(value).replace(",", "").replace("万", "").strip())
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def _format_bid_amount(value: Any) -> str:
    amt = _float_amount(value)
    return f"{amt:,.2f} 万元" if amt is not None else "-"


def _dist_rows(
    payload: Any,
    *keys: str,
    label_aliases: tuple = ("range", "subjectMatter", "area", "product"),
    count_aliases: tuple = ("count", "times"),
) -> List[Dict[str, Any]]:
    payload = payload if isinstance(payload, dict) else {}
    target = None
    for key in keys:
        if any(isinstance(x, dict) for x in _first_list(payload.get(key))):
            target = payload.get(key)
            break
    if target is None:
        return []
    rows = []
    for item in _first_list(target):
        if not isinstance(item, dict):
            continue
        label = next((_text(item.get(a)) for a in label_aliases if item.get(a) not in (None, "", [])), "-")
        count = next((_text(item.get(a)) for a in count_aliases if item.get(a) not in (None, "")), "-")
        percent = _text(item.get("percent")) if item.get("percent") is not None else "-"
        rows.append({"名称": label, "数量": count, "占比": percent})
    return rows


def _trend_rows(payload: Any, key: str) -> List[Dict[str, Any]]:
    payload = payload if isinstance(payload, dict) else {}
    return [
        {"年份": _text(item.get("year")), "数量": _text(item.get("count"))}
        for item in _first_list(payload.get(key))
        if isinstance(item, dict)
    ]


def _compact_raw_item(item: Mapping[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k in (
        "biddingId", "biddingProjectID", "title", "biddingAnncTitle",
        "infoType", "biddingInfoType", "role", "publishDate", "biddingPublishTime",
        "endDate", "biddingEndTime", "projectAmount", "biddingProjectAmount",
        "biddingWinningVolume", "projectRegion", "biddingRegion",
        "subjectMatterList", "biddingSubjectMatter",
        "purchasingBidderList", "biddingPurchasingInfoList",
        "biddingWinningInfoList", "biddingAgentInfoList",
        "_project_group_key", "_lifecycle_duplicate", "_is_corrective",
        "_notice_stage", "_amount_anomaly", "_amount_anomaly_note",
    ):
        if item.get(k) not in (None, "", [], {}):
            out[k] = item[k]
    raw_txt = item.get("contentExcerpt") or item.get("biddingContent")
    if raw_txt:
        out["contentExcerpt"] = _text(raw_txt, limit=1500)
    return out


# --------------------------------------------------------------------------- #
# Enterprise resolution & product manifest
# --------------------------------------------------------------------------- #

def resolve_enterprise_name(raw: str) -> Dict[str, Any]:
    raw = (raw or "").strip()
    if not raw:
        return {"keyword": "", "enterprise": "", "resolved": False, "reason": "关键词为空"}
    if any(suffix in raw for suffix in ("公司", "集团", "有限", "院", "厂", "中心", "事务所", "合作社", "合伙")):
        return {"keyword": raw, "enterprise": raw, "resolved": True, "reason": "视为企业全称"}
    fuzzy = _safe_call(T_FUZZY, {"matchKeyword": raw, "pageSize": 1})
    fuzzy_total = _int(_safe_total(fuzzy))
    if fuzzy_total is not None and fuzzy_total > 1:
        return {
            "keyword": raw,
            "enterprise": raw,
            "resolved": False,
            "reason": f"模糊查询返回多候选（{fuzzy_total} 家），请确认具体企业全称",
            "fuzzy_total": fuzzy_total,
        }
    rec = _first_record(fuzzy)
    name = str(rec.get("name") or "").strip()
    if name:
        return {"keyword": raw, "enterprise": name, "resolved": True, "reason": "由关键词模糊查询补全", "fuzzy_total": fuzzy_total, "record": rec}
    return {"keyword": raw, "enterprise": raw, "resolved": False, "reason": "模糊查询未命中精确企业全称"}


def _requested_products(subject: Mapping[str, Any], search_mode: bool) -> List[Dict[str, str]]:
    extra = [k for k in (subject.get("opportunity_products") or []) if k in _OPPORTUNITY_PRODUCT_MAP]
    if search_mode:
        rows = [{"name": "招投标检索", "product_id": "66bf124bf134a4c21b4fc34c"}]
        rows.extend(_OPPORTUNITY_PRODUCT_MAP[k] for k in extra)
        return rows
    rows: List[Dict[str, str]] = []
    if str(subject.get("resolve_reason") or "") not in ("", "视为企业全称", "关键词为空"):
        rows.append({"name": "企业模糊查询", "product_id": "675cea1f0e009a9ea37edaa1"})
    if subject.get("blocked_reason"):
        return rows
    rows.extend([
        {"name": "中标信息统计", "product_id": "6707813f7427e966078e391d"},
        {"name": "招标信息统计", "product_id": "6707813f7427e966078e392f"},
        {"name": "采购信息统计", "product_id": "6725e5b9ba65854594baebbc"},
        {"name": "招投标信息", "product_id": "66bf124bf134a4c21b4fc2fa"},
        {"name": "拟建公告", "product_id": "66f3d8c064bd2be52d68a134"},
    ])
    rows.extend(_OPPORTUNITY_PRODUCT_MAP[k] for k in extra)
    return rows


# --------------------------------------------------------------------------- #
# Core extraction (enterprise & search)
# --------------------------------------------------------------------------- #

def _extract_enterprise_core(win: Any, tender: Any, proc: Any, info: Any, planned: Any) -> Dict[str, Any]:
    win = win if isinstance(win, dict) else {}
    tender = tender if isinstance(tender, dict) else {}
    proc = proc if isinstance(proc, dict) else {}

    win_amount = _dist_rows(win, "winbidAmountStatList", label_aliases=("range",))
    win_area = _dist_rows(win, "winbidAreaStat", label_aliases=("area",))
    win_subject, m_win = merge_case_variant_dist_rows(_dist_rows(win, "winbidStatList", label_aliases=("subjectMatter",)))
    win_trend = _trend_rows(win, "winbidTrend")

    tender_amount = _dist_rows(tender, "tenderAmountStatList", label_aliases=("range",))
    tender_area = _dist_rows(tender, "tenderAreaStat", label_aliases=("area",))
    tender_subject, m_ten = merge_case_variant_dist_rows(_dist_rows(tender, "tenderStatList", label_aliases=("subjectMatter",)))
    tender_trend = _trend_rows(tender, "tenderTrend")

    proc_product, m_proc = merge_case_variant_dist_rows(_dist_rows(proc, "purchasingProductStatList", label_aliases=("product",), count_aliases=("count",)))
    proc_area = _dist_rows(proc, "purchasingAreaStatList", label_aliases=("area",), count_aliases=("times",))

    clean_info, info_audit = clean_bidding_items(_first_list(info), dataset_label="企业招投标明细")
    clean_planned, planned_audit = clean_planned_items(_first_list(planned))

    info_rows: List[Dict[str, Any]] = []
    raw_items: List[Dict[str, Any]] = []
    customer_counter: Dict[str, int] = {}
    role_counter: Dict[str, int] = {}
    info_type_counter: Dict[str, int] = {}
    win_amounts: List[float] = []

    for item in clean_info:
        raw_items.append(_compact_raw_item(item))
        info_rows.append({
            "公告标题": _text(item.get("title")) or "-",
            "公告类型": _text(item.get("infoType")) or "-",
            "招投标角色": _text(item.get("role")) or "-",
            "项目地区": _text(_flatten_region(item.get("projectRegion"))) or "-",
            "项目金额": _format_bid_amount(item.get("projectAmount")),
            "公告时间": _text(item.get("publishDate")) or "-",
            "标的物": _join_list(item.get("subjectMatterList")),
        })
        for pb in _first_list(item.get("purchasingBidderList")):
            if isinstance(pb, dict):
                cname = _text(pb.get("name"))
                if cname:
                    customer_counter[cname] = customer_counter.get(cname, 0) + 1
        role = _text(item.get("role"))
        if role:
            role_counter[role] = role_counter.get(role, 0) + 1
        itype = _text(item.get("infoType"))
        if itype:
            info_type_counter[itype] = info_type_counter.get(itype, 0) + 1
        if item.get("role") in ("中标", "候选") and not item.get("_amount_anomaly"):
            amt = _float_amount(item.get("projectAmount"))
            if amt is not None:
                win_amounts.append(amt)

    planned_rows = [
        {
            "项目名称": _text(item.get("ppTitle")) or "-",
            "建设地点": _text(_flatten_region(item.get("ppRegion"))) or "-",
            "发布时间": _text(item.get("ppPublishTime")) or "-",
            "评审时间": _text(item.get("ppApprovalTime")) or "-",
            "待采设备": _join_list(item.get("deviceList")),
            "项目内容": _text(item.get("ppContent"), limit=120) or "-",
        }
        for item in clean_planned
    ]

    return {
        "win_subject": win_subject,
        "win_amount": win_amount,
        "win_area": win_area,
        "win_trend": win_trend,
        "tender_subject": tender_subject,
        "tender_amount": tender_amount,
        "tender_area": tender_area,
        "tender_trend": tender_trend,
        "proc_product": proc_product,
        "proc_area": proc_area,
        "customer_top": [{"客户/采购方": k, "出现次数": v} for k, v in sorted(customer_counter.items(), key=lambda x: x[1], reverse=True)],
        "role_dist": [{"角色": k, "数量": v} for k, v in sorted(role_counter.items(), key=lambda x: x[1], reverse=True)],
        "info_type_dist": [{"信息类型": k, "数量": v} for k, v in sorted(info_type_counter.items(), key=lambda x: x[1], reverse=True)],
        "win_amounts": win_amounts,
        "info_records": info_rows,
        "planned_records": planned_rows,
        "raw_bidding_items": raw_items,
        "_hygiene_audits": [info_audit, planned_audit],
        "_merged_dist_labels": m_win + m_ten + m_proc,
    }


def _extract_search_core(search: Any) -> Dict[str, Any]:
    clean_search, search_audit = clean_bidding_items(_first_list(search), dataset_label="招投标市场检索")
    rows: List[Dict[str, Any]] = []
    raw_items: List[Dict[str, Any]] = []
    for item in clean_search:
        raw_items.append(_compact_raw_item(item))
        rows.append({
            "公告标题": _text(item.get("biddingAnncTitle") or item.get("title")) or "-",
            "公告类型": _text(item.get("biddingInfoType") or item.get("infoType")) or "-",
            "项目类型": _text(item.get("biddingProjectType")) or "-",
            "项目地区": _flatten_region(item.get("biddingRegion") or item.get("projectRegion")) or "-",
            "公告时间": _text(item.get("biddingPublishTime") or item.get("publishDate")) or "-",
            "截止时间": _text(item.get("biddingEndTime") or item.get("endDate")) or "-",
            "项目编号": _text(item.get("biddingProjectID")) or "-",
            "项目金额": _format_bid_amount(item.get("projectAmount") or item.get("biddingProjectAmount") or item.get("projectAmountValue")),
            "币种": _text(item.get("projectAmountCurrency") or item.get("biddingProjectAmountCurrency") or item.get("currency")) or "-",
        })
    return {
        "search_records": rows,
        "raw_bidding_items": raw_items,
        "_hygiene_audits": [search_audit],
        "_merged_dist_labels": 0,
    }


def _quality_report(core: Mapping[str, Any], search_mode: bool) -> Dict[str, Any]:
    dim_keys = (
        ("search_records",)
        if search_mode
        else (
            "win_subject", "win_amount", "win_area", "win_trend",
            "tender_subject", "tender_amount", "tender_area", "tender_trend",
            "proc_product", "proc_area", "info_records", "planned_records",
        )
    )
    populated = sum(1 for k in dim_keys if core.get(k) not in (None, "", [], {}))
    total = len(dim_keys)
    return {
        "total_sections": total,
        "populated_sections": populated,
        "empty_sections": total - populated,
        "coverage_pct": round(populated / max(1, total) * 100),
    }


def _collect_optional_opportunities(
    match_kw: str,
    *,
    include_potential: bool,
    include_purchase: bool,
    product_keywords: Sequence[str],
    relevance_terms: Sequence[str],
    strict_potential_relevance: bool,
    industry: Optional[str],
    bidding_interval: Optional[str],
    bidding_region: Optional[str],
    page_size: int,
    subject: Dict[str, Any],
) -> tuple[Any, Any, Dict[str, Any], List[Dict[str, Any]]]:
    avail = _available_tool_names()
    used: List[str] = []
    potential_clean: Any = None
    purchase_clean: Any = None
    detail_map: Dict[str, Any] = {}
    hygiene_audits: List[Dict[str, Any]] = []

    search_terms = [str(k).strip() for k in product_keywords if str(k).strip()]
    if not search_terms and match_kw:
        search_terms = [match_kw]
    if search_terms:
        subject["derived_product_keywords"] = search_terms

    if include_potential and (not avail or T_POTENTIAL in avail):
        p_args: Dict[str, Any] = {"pageSize": min(max(page_size, 1), 30)}
        if search_terms:
            p_args["matchKeyword"] = search_terms[0]
        elif match_kw:
            p_args["matchKeyword"] = match_kw
        if industry:
            p_args["industry"] = industry
        if bidding_interval:
            p_args["biddingInterval"] = bidding_interval
        if bidding_region:
            p_args["biddingRegion"] = bidding_region
        res = _safe_call(T_POTENTIAL, p_args)
        if not _is_api_error(res):
            clean_pot, pot_audit = clean_potential_items(
                _first_list(res),
                relevance_terms=list(relevance_terms) + search_terms,
                strict_relevance=strict_potential_relevance,
            )
            hygiene_audits.append(pot_audit)
            potential_clean = {"resultList": clean_pot, "total": len(clean_pot)}
            used.append("potential")
            if not avail or T_BIDDING_DETAIL in avail:
                for item in clean_pot[:2]:
                    annc_id = item.get("latestBiddingAnncId") if isinstance(item, dict) else None
                    if annc_id:
                        det = _safe_call(T_BIDDING_DETAIL, {"matchKeyword": str(annc_id)})
                        if not _is_api_error(det) and isinstance(det, dict):
                            detail_map[str(annc_id)] = det
                            if "bidding_detail" not in used:
                                used.append("bidding_detail")

    if include_purchase and search_terms and (not avail or T_PURCHASE_SEARCH in avail):
        raw_pur_all: List[Dict[str, Any]] = []
        for kw in search_terms[:2]:
            pur_args: Dict[str, Any] = {"matchKeyword": kw, "pageSize": min(max(page_size, 1), 15)}
            if bidding_region:
                pur_args["purchaseAddress"] = bidding_region
            res_pur = _safe_call(T_PURCHASE_SEARCH, pur_args)
            if not _is_api_error(res_pur):
                if "purchase_search" not in used:
                    used.append("purchase_search")
                for row in _first_list(res_pur):
                    if isinstance(row, Mapping):
                        r_copy = dict(row)
                        r_copy["_matched_keyword"] = kw
                        raw_pur_all.append(r_copy)
        clean_pur, pur_audit = clean_purchase_items(raw_pur_all)
        hygiene_audits.append(pur_audit)
        purchase_clean = {"resultList": clean_pur, "total": len(clean_pur)}
        if not avail or T_PURCHASE_DETAIL in avail:
            for item in clean_pur[:3]:
                pid = item.get("purchaseId") if isinstance(item, dict) else None
                if pid:
                    det = _safe_call(T_PURCHASE_DETAIL, {"matchKeyword": str(pid)})
                    if not _is_api_error(det) and isinstance(det, dict):
                        detail_map[str(pid)] = det
                        if "purchase_detail" not in used:
                            used.append("purchase_detail")

    if used:
        subject["opportunity_products"] = used
    return potential_clean, purchase_clean, detail_map, hygiene_audits


def _attach_forensics_and_model(
    bundle: Dict[str, Any],
    *,
    dry_run: bool,
    search_mode: bool,
    deep_probe: bool,
    probe_top: int,
    enabled_modules: Dict[str, bool],
    potential_raw: Any,
    purchase_raw: Any,
    detail_map: Optional[Dict[str, Any]],
    hygiene_audits: List[Dict[str, Any]],
    merged_dist_labels: int,
    mode: str,
    probe_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    core = bundle["core_analysis"]
    subject_name = str((bundle.get("subject") or {}).get("enterprise") or (bundle.get("subject") or {}).get("match_raw") or "招投标市场")
    raw_items = [dict(x) for x in (core.get("raw_bidding_items") or []) if isinstance(x, Mapping)]

    forensics = build_bidding_forensics(
        raw_items,
        subject_name=subject_name,
        search_mode=search_mode,
        probe_result=probe_result,
        dry_run=dry_run,
    )
    forensics["deep_probe_enabled"] = bool(deep_probe)
    if not deep_probe:
        forensics["buyer_winner_links"] = []
        forensics["collusion_clues"] = []
        forensics["probed_profiles"] = []
        if isinstance(forensics.get("summary_kpis"), dict):
            forensics["summary_kpis"]["buyer_winner_links"] = 0
            forensics["summary_kpis"]["collusion_clues"] = 0
            forensics["summary_kpis"]["probed_entities"] = 0
    core["bidding_forensics"] = forensics

    bundle["data_source"]["enabled_modules"] = enabled_modules
    bundle["data_source"]["data_hygiene"] = summarize_hygiene(hygiene_audits, merged_dist_labels=merged_dist_labels)

    opp_model = build_bidding_opportunity_model(
        bundle,
        potential_raw=potential_raw,
        purchase_raw=purchase_raw,
        detail_map=detail_map,
        search_mode=search_mode,
        dry_run=dry_run,
        mode=mode,
        enabled_modules=enabled_modules,
    )
    core["bidding_opportunities"] = opp_model
    core["bidding_profiles"] = opp_model.get("dual_profiles") or build_dual_bidding_profiles(
        core, subject_name=subject_name, search_mode=search_mode
    )

    cf = opp_model.get("caliber_formal") or {}
    bundle["caliber"] = {
        "match_target": subject_name,
        "match_type": "招投标市场检索" if search_mode else "企业主体全维度标讯分析",
        "data_scope": cf.get("data_scope") or "-",
        "reference_basis": cf.get("reference_basis") or "公开招投标与企业采购公示平台数据。",
        "limit": cf.get("attention_text") or "-",
        "products": [p["name"] for p in bundle["data_source"].get("products") or []],
    }
    return bundle


# --------------------------------------------------------------------------- #
# Public collection entrypoints
# --------------------------------------------------------------------------- #

def build_dry_run_bundle(
    raw: str = "示例科技有限公司",
    keyword_type: str = "name",
    search_mode: bool = False,
    *,
    mode: str = "auto",
    potential_enabled: bool = True,
    purchase_enabled: bool = True,
    deep_probe_enabled: bool = True,
) -> Dict[str, Any]:
    """Build a realistic, self-contained V2 dry-run data bundle without external MCP calls."""
    ent = (raw or "示例科技有限公司").strip()
    today = dt.date.today()
    d_rec = lambda days: (today - dt.timedelta(days=days)).isoformat()
    d_fut = lambda days: (today + dt.timedelta(days=days)).isoformat()

    win_raw = {
        "winbidStatList": [
            {"subjectMatter": "智能控制系统", "count": 48, "percent": "34.29%"},
            {"subjectMatter": "工业伺服驱动器", "count": 35, "percent": "25.00%"},
            {"subjectMatter": "自动化产线集成", "count": 26, "percent": "18.57%"},
            {"subjectMatter": "配电与变频设备", "count": 19, "percent": "13.57%"},
            {"subjectMatter": "运维技术服务", "count": 12, "percent": "8.57%"},
        ],
        "winbidAmountStatList": [
            {"range": "500万及以上", "count": 52, "percent": "37.14%"},
            {"range": "100万~500万", "count": 58, "percent": "41.43%"},
            {"range": "50万~100万", "count": 20, "percent": "14.29%"},
            {"range": "50万以下", "count": 10, "percent": "7.14%"},
        ],
        "winbidAreaStat": [
            {"area": "江苏省", "count": 42, "percent": "30.00%"},
            {"area": "广东省", "count": 36, "percent": "25.71%"},
            {"area": "浙江省", "count": 28, "percent": "20.00%"},
            {"area": "上海市", "count": 20, "percent": "14.29%"},
            {"area": "四川省", "count": 14, "percent": "10.00%"},
        ],
        "winbidTrend": [
            {"year": "2022", "count": 24},
            {"year": "2023", "count": 34},
            {"year": "2024", "count": 41},
            {"year": "2025", "count": 52},
            {"year": str(today.year), "count": 18},
        ],
    }
    tender_raw = {
        "tenderStatList": [
            {"subjectMatter": "精密元器件", "count": 32, "percent": "38.10%"},
            {"subjectMatter": "工业视觉检测模块", "count": 24, "percent": "28.57%"},
            {"subjectMatter": "MES软件升级", "count": 16, "percent": "19.05%"},
            {"subjectMatter": "洁净厂房机电改造", "count": 12, "percent": "14.28%"},
        ],
        "tenderAmountStatList": [
            {"range": "500万及以上", "count": 18, "percent": "21.43%"},
            {"range": "100万~500万", "count": 40, "percent": "47.62%"},
            {"range": "50万~100万", "count": 18, "percent": "21.43%"},
            {"range": "50万以下", "count": 8, "percent": "9.52%"},
        ],
        "tenderAreaStat": [
            {"area": "广东省", "count": 45, "percent": "53.57%"},
            {"area": "江苏省", "count": 25, "percent": "29.76%"},
            {"area": "湖北省", "count": 14, "percent": "16.67%"},
        ],
        "tenderTrend": [
            {"year": "2022", "count": 14},
            {"year": "2023", "count": 19},
            {"year": "2024", "count": 26},
            {"year": "2025", "count": 31},
            {"year": str(today.year), "count": 11},
        ],
    }
    proc_raw = {
        "purchasingProductStatList": [
            {"product": "工业机器人控制器", "count": 14, "percent": "46.67%"},
            {"product": "伺服电机模组", "count": 10, "percent": "33.33%"},
            {"product": "PLC控制柜", "count": 6, "percent": "20.00%"},
        ],
        "purchasingAreaStatList": [
            {"area": "广东省", "times": 18, "percent": "60.00%"},
            {"area": "江苏省", "times": 12, "percent": "40.00%"},
        ],
    }
    info_raw = {
        "total": 140,
        "resultList": [
            {
                "biddingId": "DRY-001", "title": f"{ent} 华东智慧制造产线智能控制系统采购中标公告",
                "infoType": "中标公告", "role": "中标", "publishDate": d_rec(18),
                "projectAmount": "680.50", "projectRegion": {"province": "江苏省", "city": "苏州市"},
                "subjectMatterList": ["智能控制系统", "工业伺服驱动器"],
                "purchasingBidderList": [{"name": "华东先进制造集团股份有限公司"}],
                "biddingWinningInfoList": [{"name": ent}],
                "biddingAgentInfoList": [{"name": "江苏国信招标代理有限公司"}],
            },
            {
                "biddingId": "DRY-002", "title": f"{ent} 华东智慧制造产线智能控制系统采购中标候选人公示",
                "infoType": "中标候选人公示", "role": "候选", "publishDate": d_rec(24),
                "projectAmount": "680.50", "projectRegion": {"province": "江苏省", "city": "苏州市"},
                "subjectMatterList": ["智能控制系统"],
                "purchasingBidderList": [{"name": "华东先进制造集团股份有限公司"}],
                "biddingWinningInfoList": [{"name": ent}],
                "biddingAgentInfoList": [{"name": "江苏国信招标代理有限公司"}],
            },
            {
                "biddingId": "DRY-003", "title": "华南新能源电池基地二期自动化产线集成中标公告",
                "infoType": "中标公告", "role": "中标", "publishDate": d_rec(62),
                "projectAmount": "1240.00", "projectRegion": {"province": "广东省", "city": "深圳市"},
                "subjectMatterList": ["自动化产线集成"],
                "purchasingBidderList": [{"name": "华南新能源科技有限公司"}],
                "biddingWinningInfoList": [{"name": ent}],
                "biddingAgentInfoList": [{"name": "深圳鹏城招采咨询有限公司"}],
            },
            {
                "biddingId": "DRY-004", "title": f"{ent} 2026年度精密元器件与工业视觉检测模块框架招标公告",
                "infoType": "招标公告", "role": "招标", "publishDate": d_rec(12),
                "projectAmount": "450.00", "projectRegion": {"province": "广东省", "city": "深圳市"},
                "subjectMatterList": ["精密元器件", "工业视觉检测模块"],
                "purchasingBidderList": [{"name": ent}],
                "biddingAgentInfoList": [{"name": "粤港澳招采代理有限公司"}],
            },
            {
                "biddingId": "DRY-005", "title": "华东先进制造集团2025年度工业伺服驱动器扩容中标公告",
                "infoType": "中标公告", "role": "中标", "publishDate": d_rec(210),
                "projectAmount": "520.00", "projectRegion": {"province": "江苏省", "city": "无锡市"},
                "subjectMatterList": ["工业伺服驱动器"],
                "purchasingBidderList": [{"name": "华东先进制造集团股份有限公司"}],
                "biddingWinningInfoList": [{"name": ent}],
                "biddingAgentInfoList": [{"name": "江苏国信招标代理有限公司"}],
            },
        ],
    }
    planned_raw = {
        "total": 4,
        "resultList": [
            {
                "ppTitle": f"{ent} 智能装备研发与总装二期基地建设项目",
                "ppRegion": {"province": "江苏省", "city": "苏州市"},
                "ppPublishTime": d_rec(35), "ppApprovalTime": d_rec(20),
                "deviceList": ["工业视觉检测模块", "自动化装配产线", "洁净空调系统"],
                "ppContent": "新建总装车间与智能化测试中心，配套自动化装配与视觉检测设备。",
            },
            {
                "ppTitle": f"{ent} 华南数字工厂能源管理与配电改造项目",
                "ppRegion": {"province": "广东省", "city": "深圳市"},
                "ppPublishTime": d_rec(50), "ppApprovalTime": d_rec(38),
                "deviceList": ["智能配电柜", "变频节能设备"],
                "ppContent": "升级厂区高低压配电与数字化能效监控系统。",
            },
        ],
    }

    subject: Dict[str, Any] = {
        "enterprise": ent,
        "matchKeyword": ent,
        "keywordType": "market_search" if search_mode else keyword_type,
        "match_raw": ent,
        "resolved": True,
        "resolve_reason": "样例演练模式",
        "derived_product_keywords": ["智能控制系统", "精密元器件"],
    }
    core = _extract_search_core(info_raw) if search_mode else _extract_enterprise_core(win_raw, tender_raw, proc_raw, info_raw, planned_raw)
    hygiene_audits = list(core.pop("_hygiene_audits", []))
    merged_dist = int(core.pop("_merged_dist_labels", 0))

    potential_raw = None
    purchase_raw = None
    if potential_enabled:
        pot_clean, pot_audit = clean_potential_items([
            {
                "enterpriseName": "华东先进制造集团股份有限公司",
                "subjectMatterList": ["智能控制系统", "工业伺服驱动器"],
                "biddingTimes": 8,
                "biddingInterval": "90天",
                "latestBiddingTime": d_rec(40),
                "biddingTimeList": [d_rec(220), d_rec(130), d_rec(40)],
                "latestBiddingAmount": "480万元",
                "latestBiddingTitle": "华东先进制造集团季度智能控制系统集采项目",
            },
            {
                "enterpriseName": "某示范园区建设运营有限公司",
                "subjectMatterList": ["智能控制系统"],
                "biddingTimes": 6,
                "biddingInterval": "0天",
                "latestBiddingTime": d_rec(15),
                "biddingTimeList": [d_rec(15), d_rec(15), d_rec(15)],
                "latestBiddingAmount": "-",
                "latestBiddingTitle": "示范园区同日多标段拆分采购公告",
            },
        ])
        hygiene_audits.append(pot_audit)
        potential_raw = {"resultList": pot_clean, "total": len(pot_clean)}
    if purchase_enabled:
        pur_clean, pur_audit = clean_purchase_items([
            {
                "purchaseId": "PUR-DRY-01",
                "purchaseTitle": "新能源产线智能控制系统及伺服驱动器直采询价",
                "purchaseProduct": "智能控制系统、伺服驱动器",
                "purchaseQuantity": "12套",
                "purchaseAddress": "江苏省苏州市",
                "purchaseEndTime": d_fut(25),
                "_matched_keyword": "智能控制系统",
            },
            {
                "purchaseId": "PUR-DRY-02",
                "purchaseTitle": "历史陈旧批次工业控制柜直采公告（已截止）",
                "purchaseProduct": "工业控制柜",
                "purchaseQuantity": "5台",
                "purchaseAddress": "广东省广州市",
                "purchaseEndTime": d_rec(180),
                "_matched_keyword": "智能控制系统",
            },
        ])
        hygiene_audits.append(pur_audit)
        purchase_raw = {"resultList": pur_clean, "total": len(pur_clean)}

    if mode == "compare":
        cmp_names = [x.strip() for x in re.split(r"[,，、;；]+", str(raw or "")) if x.strip()]
        cmp_model = build_dry_run_compare_model(cmp_names)
        sname = cmp_model["subject_name"]
        meta = get_scenario_meta("compare")
        return {
            "schema_version": "v2",
            "domain": "bidding",
            "title": f"{sname} · {meta['report_title_suffix']}",
            "subject": {
                "enterprise": sname,
                "matchKeyword": raw,
                "keywordType": "compare",
                "match_raw": raw,
                "resolved": True,
                "resolve_reason": "多竞品对标样例演练模式",
                "compare_enterprises": cmp_model["full_names"],
            },
            "metrics": compare_report_metrics(cmp_model),
            "caliber": {
                "match_target": sname,
                "match_type": "多竞品中标横向对标",
                "data_scope": cmp_model["caliber_formal"]["data_scope"],
                "reference_basis": cmp_model["caliber_formal"]["reference_basis"],
                "limit": cmp_model["caliber_formal"]["attention_text"],
                "products": ["中标信息统计", "企业招投标明细", "企业工商基础信息"],
            },
            "executive_highlights": cmp_model["executive_highlights"],
            "core_analysis": {
                "scenario_mode": "compare",
                "competitor_compare": cmp_model,
            },
            "data_source": {
                "mcp_server": "bidding-mcp-server",
                "scenario_mode": "compare",
                "products": [
                    {"name": "中标信息统计", "product_id": "6707813f7427e966078e391d"},
                    {"name": "企业招投标明细", "product_id": "66bf124bf134a4c21b4fc2fa"},
                    {"name": "企业工商基础信息", "product_id": "66dbccbec7a7e3460f5e613f"},
                ],
                "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "dry_run": True,
                "tool_errors": [],
                "blocked_reason": None,
                "quality_report": {"total_sections": 5, "populated_sections": 5, "empty_sections": 0, "coverage_pct": 100},
                "search_mode": False,
                "enabled_modules": {
                    "opportunities_enabled": False,
                    "potential_enabled": False,
                    "purchase_enabled": False,
                    "deep_probe_enabled": False,
                },
                "data_hygiene": cmp_model["data_hygiene"],
            },
        }
    if mode == "market":
        mkt_model = build_dry_run_market_model(ent)
        meta = get_scenario_meta("market")
        return {
            "schema_version": "v2",
            "domain": "bidding",
            "title": f"{ent} · {meta['report_title_suffix']}",
            "subject": {
                "enterprise": ent,
                "matchKeyword": ent,
                "keywordType": "market_search",
                "match_raw": ent,
                "resolved": True,
                "resolve_reason": "细分赛道格局样例演练模式",
            },
            "metrics": [
                {"label": "近12个月标讯总量", "value": f"{mkt_model['kpis']['total_12m']:,} 条", "hint": "按月切片汇总总量"},
                {"label": "有效样本标讯", "value": f"{mkt_model['kpis']['sample_clean_count']} 条", "hint": "去重后近期活跃标讯"},
                {"label": "活跃中标玩家", "value": f"{mkt_model['kpis']['unique_winners']} 家", "hint": f"CR3 约 {mkt_model['kpis']['cr3_pct']:.2f}%"},
            ],
            "caliber": {
                "match_target": ent,
                "match_type": "细分赛道招采景气与格局分析",
                "data_scope": mkt_model["caliber_formal"]["data_scope"],
                "reference_basis": mkt_model["caliber_formal"]["reference_basis"],
                "limit": mkt_model["caliber_formal"]["attention_text"],
                "products": ["招投标公告多维检索", "招投标公告详情"],
            },
            "executive_highlights": mkt_model["executive_highlights"],
            "core_analysis": {
                "scenario_mode": "market",
                "market_landscape": mkt_model,
            },
            "data_source": {
                "mcp_server": "bidding-mcp-server",
                "scenario_mode": "market",
                "products": [
                    {"name": "招投标公告多维检索", "product_id": "66bf124bf134a4c21b4fc34c"},
                    {"name": "招投标公告详情", "product_id": "66bf124bf134a4c21b4fc367"},
                ],
                "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "dry_run": True,
                "tool_errors": [],
                "blocked_reason": None,
                "quality_report": {"total_sections": 5, "populated_sections": 5, "empty_sections": 0, "coverage_pct": 100},
                "search_mode": True,
                "enabled_modules": {
                    "opportunities_enabled": False,
                    "potential_enabled": False,
                    "purchase_enabled": False,
                    "deep_probe_enabled": False,
                },
                "data_hygiene": mkt_model["data_hygiene"],
            },
        }

    if mode == "compliance":
        potential_enabled = False
        purchase_enabled = False
        deep_probe_enabled = True

    enabled = {
        "opportunities_enabled": bool(potential_enabled or purchase_enabled),
        "potential_enabled": bool(potential_enabled),
        "purchase_enabled": bool(purchase_enabled),
        "deep_probe_enabled": bool(deep_probe_enabled),
    }
    scen_mode = "compliance" if mode == "compliance" else "enterprise"
    meta = get_scenario_meta(scen_mode)
    bundle: Dict[str, Any] = {
        "schema_version": "v2",
        "domain": "bidding",
        "title": f"{ent} · {meta['report_title_suffix']}",
        "subject": subject,
        "core_analysis": {**core, "scenario_mode": scen_mode},
        "data_source": {
            "mcp_server": "bidding-mcp-server",
            "scenario_mode": scen_mode,
            "products": _requested_products(subject, search_mode),
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": True,
            "tool_errors": [],
            "blocked_reason": None,
            "quality_report": _quality_report(core, search_mode),
            "search_mode": search_mode,
        },
    }
    res_b = _attach_forensics_and_model(
        bundle,
        dry_run=True,
        search_mode=search_mode,
        deep_probe=deep_probe_enabled,
        probe_top=10,
        enabled_modules=enabled,
        potential_raw=potential_raw,
        purchase_raw=purchase_raw,
        detail_map={},
        hygiene_audits=hygiene_audits,
        merged_dist_labels=merged_dist,
        mode=mode,
    )
    if scen_mode == "compliance":
        opp = (res_b.get("core_analysis") or {}).get("bidding_opportunities") or {}
        res_b["executive_highlights"] = build_compliance_executive_cards(
            ent, opp.get("forensics") or {}, len(opp.get("notice_records") or []),
        )
    return res_b


@paid_call_scope
def collect_enterprise_bundle(
    raw: str,
    keyword_type: str = "name",
    *,
    page_size: int = 50,
    planned_page_size: int = 50,
    max_pages: int = 1,
    potential_enabled: bool = True,
    purchase_enabled: bool = True,
    deep_probe: bool = True,
    probe_top: int = 10,
    product_keywords: Sequence[str] = (),
    industry: Optional[str] = None,
    bidding_interval: Optional[str] = None,
    bidding_region: Optional[str] = None,
    mode: str = "auto",
) -> Dict[str, Any]:
    if isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1:
        raise ValueError("max_pages 必须为正整数")
    if any(type(size) is not int or not 1 <= size <= 50 for size in (page_size, planned_page_size)):
        raise ValueError("招投标及拟建项目单页条数须在 1 到 50 之间")
    resolved = resolve_enterprise_name(raw)
    subject: Dict[str, Any] = {
        "enterprise": resolved.get("enterprise") or raw,
        "matchKeyword": resolved.get("enterprise") or raw,
        "keywordType": keyword_type,
        "match_raw": raw,
        "resolved": bool(resolved.get("resolved")),
        "resolve_reason": resolved.get("reason", ""),
    }
    if not resolved.get("resolved"):
        subject["blocked_reason"] = resolved.get("reason") or "企业主体未唯一解析"
        core = _extract_enterprise_core({}, {}, {}, {}, {})
        core.pop("_hygiene_audits", None)
        core.pop("_merged_dist_labels", None)
        bundle: Dict[str, Any] = {
            "schema_version": "v2",
            "domain": "bidding",
            "title": f"{subject['enterprise']} · 标讯机会决策分析",
            "subject": subject,
            "core_analysis": core,
            "data_source": {
                "mcp_server": "bidding-mcp-server",
                "products": _requested_products(subject, False),
                "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "dry_run": False,
                "tool_errors": [],
                "blocked_reason": subject["blocked_reason"],
                "quality_report": _quality_report(core, False),
                "search_mode": False,
            },
        }
        return _attach_forensics_and_model(
            bundle, dry_run=False, search_mode=False, deep_probe=False, probe_top=0,
            enabled_modules={"opportunities_enabled": False, "potential_enabled": False, "purchase_enabled": False, "deep_probe_enabled": False},
            potential_raw=None, purchase_raw=None, detail_map={}, hygiene_audits=[], merged_dist_labels=0, mode=mode,
        )

    enterprise = resolved["enterprise"]
    mk_args: Dict[str, Any] = {"matchKeyword": enterprise, "keywordType": keyword_type}
    win = _safe_call(T_WIN_STATS, mk_args)
    tender = _safe_call(T_TENDER_STATS, mk_args)
    proc = _safe_call(T_PROCUREMENT_STATS, mk_args)
    info = collect_detail_pages(
        _safe_call, T_BIDDING_INFO, {**mk_args, "pageSize": page_size},
        get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=max_pages,
    )
    planned = collect_detail_pages(
        _safe_call, T_PLANNED, {**mk_args, "pageSize": planned_page_size},
        get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=max_pages,
    )

    core = _extract_enterprise_core(win, tender, proc, info, planned)
    hygiene_audits: List[Dict[str, Any]] = list(core.pop("_hygiene_audits", []))
    merged_dist = int(core.pop("_merged_dist_labels", 0))
    tool_errors = _failed_tools({"中标信息统计": win, "招标信息统计": tender, "采购信息统计": proc, "招投标参与明细": info, "拟建项目": planned})

    is_compliance = str(mode or "").strip().lower() == "compliance"
    if is_compliance:
        potential_enabled = False
        purchase_enabled = False
        deep_probe = True
    scen_mode = "compliance" if is_compliance else "enterprise"
    meta = get_scenario_meta(scen_mode)

    bundle = {
        "schema_version": "v2",
        "domain": "bidding",
        "title": f"{enterprise} · {meta['report_title_suffix']}",
        "subject": subject,
        "core_analysis": {**core, "scenario_mode": scen_mode},
        "data_source": {
            "mcp_server": "bidding-mcp-server",
            "scenario_mode": scen_mode,
            "products": _requested_products(subject, False),
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": False,
            "tool_errors": tool_errors,
            "blocked_reason": None,
            "quality_report": _quality_report(core, False),
            "search_mode": False,
        },
    }
    attach_pagination(bundle, {"招投标参与明细": info, "拟建项目": planned})

    probe_result: Optional[Dict[str, Any]] = None
    inferred_industry = ""
    raw_items = core.get("raw_bidding_items") or []
    if deep_probe and raw_items:
        avail = _available_tool_names()
        detail_cap = max(25, probe_top + 10) if is_compliance else max(10, probe_top)
        raw_items = enrich_bidding_details(raw_items, _safe_call, avail, max_details=detail_cap)
        core["raw_bidding_items"] = raw_items
        bundle["core_analysis"]["raw_bidding_items"] = raw_items
        targets = select_probe_targets(raw_items, enterprise, False, max_entities=max(1, probe_top))
        if targets:
            probe_result = probe_entities_equity_and_risk(targets, max_entities=max(1, probe_top))
            profs = (probe_result or {}).get("profiles") or {}
            subj_prof = profs.get(enterprise) if isinstance(profs, Mapping) else None
            if isinstance(subj_prof, Mapping) and subj_prof.get("industry"):
                inferred_industry = str(subj_prof["industry"]).strip()

    potential_raw = purchase_raw = detail_map = None
    if potential_enabled or purchase_enabled:
        derived_kws = derive_product_keywords(
            win_subject=core.get("win_subject") or [],
            tender_subject=core.get("tender_subject") or [],
            proc_product=core.get("proc_product") or [],
            raw_items=raw_items,
            explicit_keywords=product_keywords or (),
            max_keywords=2,
        )
        rel_terms = derived_kws + [
            str(r.get("名称") or "").strip()
            for r in (core.get("win_subject") or [])[:5] + (core.get("tender_subject") or [])[:5]
            if isinstance(r, Mapping) and r.get("名称")
        ]
        potential_raw, purchase_raw, detail_map, opp_audits = _collect_optional_opportunities(
            "",
            include_potential=potential_enabled,
            include_purchase=purchase_enabled,
            product_keywords=derived_kws,
            relevance_terms=rel_terms,
            strict_potential_relevance=True,
            industry=industry or inferred_industry or None,
            bidding_interval=bidding_interval,
            bidding_region=bidding_region,
            page_size=page_size,
            subject=subject,
        )
        hygiene_audits.extend(opp_audits)
        bundle["data_source"]["products"] = _requested_products(subject, False)

    enabled = {
        "opportunities_enabled": bool(potential_enabled or purchase_enabled),
        "potential_enabled": bool(potential_enabled),
        "purchase_enabled": bool(purchase_enabled),
        "deep_probe_enabled": bool(deep_probe),
    }
    res_bundle = _attach_forensics_and_model(
        bundle,
        dry_run=False,
        search_mode=False,
        deep_probe=deep_probe,
        probe_top=probe_top,
        enabled_modules=enabled,
        potential_raw=potential_raw,
        purchase_raw=purchase_raw,
        detail_map=detail_map,
        hygiene_audits=hygiene_audits,
        merged_dist_labels=merged_dist,
        mode=mode,
        probe_result=probe_result,
    )
    if is_compliance:
        opp = (res_bundle.get("core_analysis") or {}).get("bidding_opportunities") or {}
        res_bundle["executive_highlights"] = build_compliance_executive_cards(
            enterprise, opp.get("forensics") or {}, len(opp.get("notice_records") or []),
        )
    return res_bundle


@paid_call_scope
def collect_compare_bundle(
    enterprises: Sequence[str],
    keyword_type: str = "name",
    *,
    page_size: int = 50,
    max_pages: int = 6,
) -> Dict[str, Any]:
    """Collect & benchmark 2-4 competitors' full historical win stats + multi-page buyer details."""
    clean_inputs = [str(x).strip() for x in enterprises if str(x or "").strip()]
    if not 2 <= len(clean_inputs) <= 4 or len(set(clean_inputs)) != len(clean_inputs):
        raise ValueError("--compare 需要提供 2 至 4 家不同企业名称（以逗号分隔）")

    comp_inputs: List[Dict[str, Any]] = []
    hygiene_audits: List[Dict[str, Any]] = []
    pagination_sources: Dict[str, Any] = {}
    tool_errors: List[str] = []
    avail = _available_tool_names()

    resolved_names = [resolve_enterprise_name(raw).get("enterprise") or raw for raw in clean_inputs]
    if len(set(resolved_names)) != len(resolved_names):
        raise ValueError("--compare 提供的企业名称匹配到同一主体")
    for ent_name in resolved_names:
        mk_args: Dict[str, Any] = {"matchKeyword": ent_name, "keywordType": keyword_type}
        win = _safe_call(T_WIN_STATS, mk_args)
        base = _safe_call(T_ENT_BASE, {"keyword": ent_name}) if (not avail or T_ENT_BASE in avail) else {}
        info = collect_detail_pages(
            _safe_call, T_BIDDING_INFO, {**mk_args, "pageSize": min(50, max(10, int(page_size)))},
            get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=max(1, int(max_pages)),
        )
        raw_rows = _first_list(info)
        cleaned_rows, aud = clean_bidding_items(raw_rows, dataset_label=f"{short_company_name(ent_name)}招投标明细")
        hygiene_audits.append(aud)
        pagination_sources[f"{short_company_name(ent_name)}招投标明细"] = info
        tool_errors.extend(_failed_tools({f"{short_company_name(ent_name)}中标统计": win, f"{short_company_name(ent_name)}招投标明细": info}))
        comp_inputs.append({
            "name": ent_name,
            "win_stats": win if isinstance(win, dict) and not _is_api_error(win) else {},
            "base_info": base if isinstance(base, dict) and not _is_api_error(base) else {},
            "raw_items": cleaned_rows,
            "bidding_total": _safe_total(info),
        })

    cmp_model = build_competitor_compare_model(comp_inputs, hygiene_audits=hygiene_audits, dry_run=False)
    sname = cmp_model["subject_name"]
    meta = get_scenario_meta("compare")
    metrics = compare_report_metrics(cmp_model)
    bundle: Dict[str, Any] = {
        "schema_version": "v2",
        "domain": "bidding",
        "title": f"{sname} · {meta['report_title_suffix']}",
        "subject": {
            "enterprise": sname,
            "matchKeyword": "、".join(cmp_model["full_names"]),
            "keywordType": "compare",
            "match_raw": ",".join(clean_inputs),
            "resolved": True,
            "resolve_reason": "多竞品中标横向对标模式",
            "compare_enterprises": cmp_model["full_names"],
        },
        "metrics": metrics,
        "caliber": {
            "match_target": sname,
            "match_type": "多竞品中标横向对标",
            "data_scope": cmp_model["caliber_formal"]["data_scope"],
            "reference_basis": cmp_model["caliber_formal"]["reference_basis"],
            "limit": cmp_model["caliber_formal"]["attention_text"],
            "products": ["中标信息统计", "企业招投标明细", "企业工商基础信息"],
        },
        "executive_highlights": cmp_model["executive_highlights"],
        "core_analysis": {
            "scenario_mode": "compare",
            "competitor_compare": cmp_model,
        },
        "data_source": {
            "mcp_server": "bidding-mcp-server",
            "scenario_mode": "compare",
            "products": [
                {"name": "中标信息统计", "product_id": "6707813f7427e966078e391d"},
                {"name": "企业招投标明细", "product_id": "66bf124bf134a4c21b4fc2fa"},
                {"name": "企业工商基础信息", "product_id": "66dbccbec7a7e3460f5e613f"},
            ],
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": False,
            "tool_errors": tool_errors,
            "blocked_reason": None,
            "quality_report": {"total_sections": 5, "populated_sections": 5, "empty_sections": 0, "coverage_pct": 100},
            "search_mode": False,
            "enabled_modules": {
                "opportunities_enabled": False,
                "potential_enabled": False,
                "purchase_enabled": False,
                "deep_probe_enabled": False,
            },
            "data_hygiene": cmp_model["data_hygiene"],
        },
    }
    attach_pagination(bundle, pagination_sources)
    return bundle


@paid_call_scope
def _collect_market_period_samples(arguments: Dict[str, Any], max_pages: int) -> Dict[str, Any]:
    """Use the existing detail-page allotment across disjoint publication windows."""
    start_key, end_key = "biddingAnncPubStartTime", "biddingAnncPubEndTime"
    start = dt.date.fromisoformat(arguments[start_key])
    end = dt.date.fromisoformat(arguments[end_key])
    days = (end - start).days + 1
    layers = min(days, max_pages)
    if layers < 2:
        return collect_detail_pages(
            _safe_call, T_BID_SEARCH, arguments, max_pages=max_pages,
            get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error,
        )
    scopes = []
    for index in range(layers):
        lower = (start + dt.timedelta(days=days * index // layers)).isoformat()
        upper = (start + dt.timedelta(days=days * (index + 1) // layers - 1)).isoformat()
        scopes.append((f"{lower} 至 {upper}", {start_key: lower, end_key: upper}))

    def published_in_scope(row: Mapping[str, Any], scope: Mapping[str, str]) -> bool:
        value = str(row.get("biddingPublishTime") or row.get("publishDate") or "")[:10]
        try:
            published = dt.date.fromisoformat(value).isoformat()
        except ValueError:
            return False
        return scope[start_key] <= published <= scope[end_key]

    return collect_partitioned_pages(
        _safe_call, T_BID_SEARCH, arguments, scopes, max_pages=max_pages,
        get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error,
        collection_mode="stratified_publication_date", disjoint=True,
        identity=lambda row: _text(row.get("biddingId")) or None, in_scope=published_in_scope,
    )


def collect_search_bundle(
    args: argparse.Namespace,
    *,
    potential_enabled: bool = True,
    purchase_enabled: bool = True,
    deep_probe: bool = True,
    probe_top: int = 10,
    product_keywords: Sequence[str] = (),
) -> Dict[str, Any]:
    search_kw = getattr(args, "search", None) or getattr(args, "industry", None) or ""
    search_args: Dict[str, Any] = {"matchKeyword": search_kw, "pageSize": args.page_size}
    opt_map = {
        "bidding_type": "biddingType", "bidding_region": "biddingRegion",
        "pub_start": "biddingAnncPubStartTime", "pub_end": "biddingAnncPubEndTime",
        "search_mode": "searchMode", "purchasing_type": "biddingPurchasingType",
        "min_amount": "biddingProjectMinAmount", "max_amount": "biddingProjectMaxAmount",
    }
    for opt, api_key in opt_map.items():
        val = getattr(args, opt, None)
        if val not in (None, ""):
            search_args[api_key] = val

    req_mode = str(getattr(args, "mode", "auto") or "auto").strip().lower()
    is_market_landscape = req_mode == "market"

    if is_market_landscape:
        # Scenario B: Track/Region Prosperity & Competitive Landscape
        eff_page_size = min(50, max(20, int(getattr(args, "page_size", 50) or 50)))
        eff_max_pages = max(1, int(getattr(args, "max_pages", 6) or 6))
        search_args["pageSize"] = eff_page_size
        base_filter = {k: v for k, v in search_args.items() if k not in ("pageSize", "pageIndex", "biddingAnncPubStartTime", "biddingAnncPubEndTime", "biddingProjectMinAmount", "biddingProjectMaxAmount")}

        # 1. Real 12-month monthly prosperity slicing (~0.2s/month)
        monthly_slices: List[Dict[str, Any]] = []
        months = _last_12_month_ranges()
        known_monthly_totals = True
        for ym, d_start, d_end in months:
            m_res = _safe_call(T_BID_SEARCH, {
                **base_filter,
                "biddingAnncPubStartTime": d_start,
                "biddingAnncPubEndTime": d_end,
                "pageSize": 1,
                "pageIndex": 1,
            })
            m_tot = _pagination_total(_safe_total(m_res)) if not _is_api_error(m_res) else None
            known_monthly_totals &= m_tot is not None and m_tot >= 0
            monthly_slices.append({"month": ym, "count": m_tot if m_tot is not None and m_tot >= 0 else None})

        # 2. Real 4-bucket market amount range distribution (~0.8s total)
        yr_start = monthly_slices[0]["month"] + "-01" if monthly_slices else "2025-01-01"
        amt_base = {**base_filter, "biddingAnncPubStartTime": getattr(args, "pub_start", None) or yr_start, "pageSize": 1, "pageIndex": 1}
        amount_buckets: List[Dict[str, Any]] = []
        for lbl, lo, hi in (
            ("100万以下", 0.01, 100.0),
            ("100万~500万", 100.0, 500.0),
            ("500万~2000万", 500.0, 2000.0),
            ("2000万以上", 2000.0, 10000000000.0),
        ):
            b_res = _safe_call(T_BID_SEARCH, {**amt_base, "biddingProjectMinAmount": lo, "biddingProjectMaxAmount": hi})
            b_tot = _safe_total(b_res) if not _is_api_error(b_res) else 0
            amount_buckets.append({"range": lbl, "count": int(b_tot or 0)})

        # 3. Use time groups only when the same-scope count shows that the ordinary page budget would be used.
        if "biddingAnncPubStartTime" not in search_args:
            search_args["biddingAnncPubStartTime"] = yr_start
        if "biddingAnncPubEndTime" not in search_args:
            search_args["biddingAnncPubEndTime"] = months[-1][2]
        can_split = (
            known_monthly_totals
            and search_args["biddingAnncPubStartTime"] == yr_start
            and search_args["biddingAnncPubEndTime"] == months[-1][2]
            and not any(key in search_args for key in ("biddingProjectMinAmount", "biddingProjectMaxAmount"))
            and sum(month["count"] for month in monthly_slices) > eff_max_pages * eff_page_size
        )
        if can_split:
            search = _collect_market_period_samples(search_args, eff_max_pages)
        else:
            search = collect_detail_pages(
                _safe_call, T_BID_SEARCH, search_args,
                get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=eff_max_pages,
            )
        raw_rows = _first_list(search)
        cleaned_rows, clean_aud = clean_bidding_items(raw_rows, dataset_label="赛道招投标样本")

        # 4. Detail-enrich top 18 winning notices for real `biddingWinningVolume` & `biddingSubjectMatter`
        avail = _available_tool_names()
        enriched_cnt = 0
        if not avail or T_BIDDING_DETAIL in avail:
            win_targets = [r for r in cleaned_rows if r.get("biddingWinningInfoList") and r.get("biddingId")]
            for item in win_targets[:18]:
                det = _safe_call(T_BIDDING_DETAIL, {"matchKeyword": str(item["biddingId"])})
                if isinstance(det, dict) and not _is_api_error(det):
                    if det.get("biddingWinningVolume"):
                        item["biddingWinningVolume"] = det["biddingWinningVolume"]
                    if det.get("biddingSubjectMatter"):
                        item["biddingSubjectMatter"] = det["biddingSubjectMatter"]
                    if det.get("biddingWinningInfoList") and not item.get("biddingWinningInfoList"):
                        item["biddingWinningInfoList"] = det["biddingWinningInfoList"]
                    enriched_cnt += 1

        reg_lbl = str(getattr(args, "bidding_region", None) or "全国")
        mkt_model = build_market_landscape_model(
            keyword=search_kw or "招投标市场",
            region_label=reg_lbl,
            monthly_slices=monthly_slices,
            amount_buckets=amount_buckets,
            cleaned_items=cleaned_rows,
            upstream_total=_safe_total(search),
            detail_enriched_count=enriched_cnt,
            hygiene_audits=[clean_aud],
            dry_run=False,
        )
        meta = get_scenario_meta("market")
        mk = mkt_model["kpis"]
        monthly_value, monthly_hint = market_monthly_count_copy(mk)
        metrics = [
            {"label": "近12个月标讯总量", "value": monthly_value, "hint": monthly_hint},
            {"label": "近期有效样本", "value": f"{mk['sample_clean_count']} 条", "hint": f"含中标结果公告 {mk['win_notice_count']} 条"},
            {"label": "活跃中标玩家", "value": f"{mk['unique_winners']} 家", "hint": f"CR3 约 {mk['cr3_pct']:.2f}% / CR5 约 {mk['cr5_pct']:.2f}%"},
            {"label": "500万以上占比", "value": f"约 {mk['large_500w_pct']:.2f}%", "hint": f"详情补齐中标额合计 {mk['disclosed_amt_display']}"},
            {"label": "活跃采购甲方", "value": f"{mk['unique_buyers']} 家", "hint": "已剔除招标代理机构干扰"},
        ]
        bundle: Dict[str, Any] = {
            "schema_version": "v2",
            "domain": "bidding",
            "title": f"{mkt_model['keyword']} · {meta['report_title_suffix']}",
            "subject": {
                "enterprise": mkt_model["keyword"],
                "matchKeyword": mkt_model["keyword"],
                "keywordType": "market_search",
                "match_raw": search_kw,
                "resolved": True,
                "resolve_reason": "细分赛道市场格局模式",
                "filters": search_args,
            },
            "metrics": metrics,
            "caliber": {
                "match_target": mkt_model["keyword"],
                "match_type": "细分赛道招采景气与格局分析",
                "data_scope": mkt_model["caliber_formal"]["data_scope"],
                "reference_basis": mkt_model["caliber_formal"]["reference_basis"],
                "limit": mkt_model["caliber_formal"]["attention_text"],
                "products": ["招投标公告多维检索", "招投标公告详情"],
            },
            "executive_highlights": mkt_model["executive_highlights"],
            "core_analysis": {
                "scenario_mode": "market",
                "market_landscape": mkt_model,
            },
            "data_source": {
                "mcp_server": "bidding-mcp-server",
                "scenario_mode": "market",
                "products": [
                    {"name": "招投标公告多维检索", "product_id": "66bf124bf134a4c21b4fc34c"},
                    {"name": "招投标公告详情", "product_id": "66bf124bf134a4c21b4fc367"},
                ],
                "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "dry_run": False,
                "tool_errors": _failed_tools({"招投标检索": search}),
                "blocked_reason": None,
                "quality_report": {"total_sections": 5, "populated_sections": 5, "empty_sections": 0, "coverage_pct": 100},
                "search_mode": True,
                "enabled_modules": {
                    "opportunities_enabled": False,
                    "potential_enabled": False,
                    "purchase_enabled": False,
                    "deep_probe_enabled": False,
                },
                "data_hygiene": mkt_model["data_hygiene"],
            },
        }
        attach_pagination(bundle, {"细分赛道标讯样本": search})
        if can_split:
            bundle["caliber"]["data_scope"] += (
                f"明细按 {search_args['biddingAnncPubStartTime']} 至 "
                f"{search_args['biddingAnncPubEndTime']} 的公告发布日期分段抽取。"
            )
        return bundle

    search = collect_detail_pages(
        _safe_call, T_BID_SEARCH, search_args,
        get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=args.max_pages,
    )
    core = _extract_search_core(search)
    hygiene_audits: List[Dict[str, Any]] = list(core.pop("_hygiene_audits", []))
    merged_dist = int(core.pop("_merged_dist_labels", 0))
    subject: Dict[str, Any] = {
        "enterprise": search_kw or "招投标市场",
        "matchKeyword": search_kw,
        "keywordType": "market_search",
        "match_raw": search_kw,
        "resolved": True,
        "resolve_reason": "市场检索模式",
        "filters": search_args,
    }
    bundle: Dict[str, Any] = {
        "schema_version": "v2",
        "domain": "bidding",
        "title": f"{subject['enterprise']} · 招投标市场机会分析",
        "subject": subject,
        "core_analysis": core,
        "data_source": {
            "mcp_server": "bidding-mcp-server",
            "products": _requested_products(subject, True),
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": False,
            "tool_errors": _failed_tools({"招投标检索": search}),
            "blocked_reason": None,
            "quality_report": _quality_report(core, True),
            "search_mode": True,
        },
    }
    attach_pagination(bundle, {"招投标检索": search})

    probe_result: Optional[Dict[str, Any]] = None
    raw_items = core.get("raw_bidding_items") or []
    if deep_probe and raw_items:
        avail = _available_tool_names()
        raw_items = enrich_bidding_details(raw_items, _safe_call, avail, max_details=max(10, probe_top))
        core["raw_bidding_items"] = raw_items
        targets = select_probe_targets(raw_items, subject["enterprise"], True, max_entities=max(1, probe_top))
        if targets:
            probe_result = probe_entities_equity_and_risk(targets, max_entities=max(1, probe_top))

    potential_raw = purchase_raw = detail_map = None
    if potential_enabled or purchase_enabled:
        explicit_kws = list(product_keywords or ()) or ([search_kw] if search_kw else [])
        potential_raw, purchase_raw, detail_map, opp_audits = _collect_optional_opportunities(
            search_kw,
            include_potential=potential_enabled,
            include_purchase=purchase_enabled,
            product_keywords=explicit_kws,
            relevance_terms=explicit_kws,
            strict_potential_relevance=bool(search_kw and not getattr(args, "industry", None)),
            industry=getattr(args, "industry", None),
            bidding_interval=getattr(args, "bidding_interval", None),
            bidding_region=getattr(args, "bidding_region", None),
            page_size=args.page_size,
            subject=subject,
        )
        hygiene_audits.extend(opp_audits)
        bundle["data_source"]["products"] = _requested_products(subject, True)

    enabled = {
        "opportunities_enabled": bool(potential_enabled or purchase_enabled),
        "potential_enabled": bool(potential_enabled),
        "purchase_enabled": bool(purchase_enabled),
        "deep_probe_enabled": bool(deep_probe),
    }
    return _attach_forensics_and_model(
        bundle,
        dry_run=False,
        search_mode=True,
        deep_probe=deep_probe,
        probe_top=probe_top,
        enabled_modules=enabled,
        potential_raw=potential_raw,
        purchase_raw=purchase_raw,
        detail_map=detail_map,
        hygiene_audits=hygiene_audits,
        merged_dist_labels=merged_dist,
        mode=getattr(args, "mode", "auto"),
        probe_result=probe_result,
    )


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main() -> None:
    parser = argparse.ArgumentParser(description="V3 Step 1: Collect, clean & model bidding intelligence into data.json.")
    parser.add_argument("--enterprise", help="企业全称或关键词（企业全维分析 / 合规专项模式）")
    parser.add_argument("--compare", help="多竞品横向对标企业列表（英文或中文逗号分隔 2–4 家企业全称）")
    parser.add_argument("--keyword-type", default="name", help="主体类型：name/nameId/regNumber/socialCreditCode")
    parser.add_argument("--search", help="招投标市场检索关键词（市场格局/检索模式；与 --enterprise/--compare 互斥）")
    parser.add_argument("--mode", choices=["auto", "enterprise", "market", "opportunity", "compliance", "compare"], default="auto")
    parser.add_argument("--industry", help="潜在机会国标行业过滤（如 制造业）")
    parser.add_argument("--product-keyword", help="指定直采与复购核心产品词（逗号分隔；企业模式未填时自动从高频标的派生）")
    parser.add_argument("--bidding-interval", help="复购周期过滤（如 1年内/6个月内）")
    parser.add_argument("--no-opportunities", action="store_true", help="关闭定期复购与企业直采（交付物彻底隐藏对应模块）")
    parser.add_argument("--no-potential", action="store_true", help="仅关闭定期复购潜在商机池")
    parser.add_argument("--no-purchase", action="store_true", help="仅关闭企业自主直采需求")
    parser.add_argument("--no-deep-probe", action="store_true", help="关闭工商股权关联与疑似串标核验")
    parser.add_argument("--probe-top", type=int, default=None, help="股权关联核查核心主体上限（默认 10；compliance 模式默认 15）")
    parser.add_argument("--bidding-type", help="信息类型 JSON 列表，如 '[\"招标公告\",\"中标公告\"]'")
    parser.add_argument("--bidding-region", help="项目地区 JSON 列表，如 '[[\"福建省\",\"厦门市\"]]'")
    parser.add_argument("--pub-start", help="发布开始日期（YYYY-MM-DD）")
    parser.add_argument("--pub-end", help="发布结束日期（YYYY-MM-DD）")
    parser.add_argument("--search-mode", help="搜索模式：标题匹配/标的物匹配/全文匹配")
    parser.add_argument("--purchasing-type", help="招标单位类型，如 政府,学校")
    parser.add_argument("--min-amount", type=float, help="项目金额最小值（万元）")
    parser.add_argument("--max-amount", type=float, help="项目金额最大值（万元）")
    parser.add_argument("--page-size", type=int, default=None, help="明细分页大小（1–50，企业及多企、市场、合规默认 50）")
    parser.add_argument("--planned-page-size", type=int, default=50, help="拟建项目每页条数（1–50，默认 50）")
    parser.add_argument("--max-pages", type=int, default=None, help="明细分页上限（默认 1；compare/market/compliance 默认 6）")
    parser.add_argument("--dry-run", action="store_true", help="离线样例模式（不调用外部 MCP）")
    parser.add_argument("--output", help="输出 data.json 路径（如 output/v2/case/data.json）")
    parser.add_argument("--output-dir", help="写入 data.json 的目录。使用 --build 时按模式生成 V3 交付物。")
    parser.add_argument("--build", action="store_true", help="按模式生成 V3 交付物，包括 Word、Excel 及 data.json，部分模式附 HTML 看板")
    parser.add_argument("--pdf", action="store_true", help="兼容旧命令的参数。V3 不生成独立 PDF。")
    args = parser.parse_args()

    if args.compare:
        args.mode = "compare"
    active_targets = sum(bool(x) for x in (args.enterprise, args.search, args.compare))
    if active_targets == 0 and not (args.mode == "opportunity" and args.industry):
        raise SystemExit("请提供 --enterprise（企业/合规分析）、--compare（多竞品对标）或 --search（细分赛道格局）")
    if active_targets > 1:
        raise SystemExit("--enterprise、--compare 与 --search 互斥，请仅选其一")

    rich_default = args.mode in ("compare", "market", "compliance")
    if args.page_size is None:
        args.page_size = 50 if rich_default or args.enterprise else 20
    if not 1 <= args.page_size <= 50 or not 1 <= args.planned_page_size <= 50:
        parser.error("--page-size 与 --planned-page-size 必须在 1 到 50 之间")
    if args.max_pages is None:
        args.max_pages = 6 if rich_default else 1
    if args.probe_top is None:
        args.probe_top = 15 if args.mode == "compliance" else 10
    if args.max_pages < 1:
        raise SystemExit("--max-pages 必须为正整数")

    pot_on = (not args.no_opportunities) and (not args.no_potential) and (args.mode not in ("compliance", "compare", "market"))
    pur_on = (not args.no_opportunities) and (not args.no_purchase) and (args.mode not in ("compliance", "compare", "market"))
    deep_on = (not args.no_deep_probe) or (args.mode == "compliance")
    explicit_kws = [x.strip() for x in re.split(r"[,，、;；]+", str(args.product_keyword or "")) if x.strip()]

    if args.dry_run:
        bundle = build_dry_run_bundle(
            args.compare or args.enterprise or args.search or args.industry or "示例科技有限公司",
            args.keyword_type,
            bool(args.search),
            mode=args.mode,
            potential_enabled=pot_on,
            purchase_enabled=pur_on,
            deep_probe_enabled=deep_on,
        )
    elif args.compare:
        cmp_list = [x.strip() for x in re.split(r"[,，、;；]+", str(args.compare)) if x.strip()]
        bundle = collect_compare_bundle(
            cmp_list,
            args.keyword_type,
            page_size=args.page_size,
            max_pages=args.max_pages,
        )
    elif args.search or (args.mode == "opportunity" and not args.enterprise):
        bundle = collect_search_bundle(
            args,
            potential_enabled=pot_on,
            purchase_enabled=pur_on,
            deep_probe=deep_on,
            probe_top=max(0, int(args.probe_top)),
            product_keywords=explicit_kws,
        )
    else:
        bundle = collect_enterprise_bundle(
            args.enterprise,
            args.keyword_type,
            page_size=args.page_size,
            planned_page_size=args.planned_page_size,
            max_pages=args.max_pages,
            potential_enabled=pot_on,
            purchase_enabled=pur_on,
            deep_probe=deep_on,
            probe_top=max(0, int(args.probe_top)),
            product_keywords=explicit_kws,
            industry=args.industry,
            bidding_interval=args.bidding_interval,
            bidding_region=args.bidding_region,
            mode=args.mode,
        )

    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(bundle, domain_slug="bidding-skill", domain_label="招投标与政企采购", is_dry_run=bool(args.dry_run))
    out_path: Optional[pathlib.Path] = None
    if args.output:
        out_path = pathlib.Path(args.output).expanduser()
    elif args.output_dir:
        out_path = pathlib.Path(args.output_dir).expanduser() / "data.json"

    from report_evidence import enrich_report
    enrich_report(bundle, "bidding")
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")
        result: Dict[str, Any] = {
            "ok": True,
            "data_json": str(out_path.resolve()),
            "dry_run": args.dry_run,
            "subject": (bundle.get("subject") or {}).get("enterprise"),
            "quality_report": (bundle.get("data_source") or {}).get("quality_report"),
        }
        if args.build:
            from build_deliverables import compile_deliverables
            built = compile_deliverables(bundle, out_path.parent, emit_pdf=args.pdf)
            result["deliverables"] = built["deliverables"]
            result["verify_gate"] = built["verify_gate"]
        print_json(result)
    else:
        print_json(bundle)


if __name__ == "__main__":
    main()
