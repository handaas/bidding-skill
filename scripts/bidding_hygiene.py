#!/usr/bin/env python3
"""First-step MCP data hygiene, deduplication, outlier detection & stats for bidding-skill.

Runs immediately after raw MCP retrieval and BEFORE statistical aggregation,
forensics, or deliverable rendering. Never mutates or fabricates upstream
proportions; records all deduplication, label-merging, and outlier flags in a
structured ``data_hygiene`` audit summary.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

_SENTINEL_STRINGS = {"", "-", "—", "--", "null", "none", "n/a", "na", "nil", "暂无", "无", "未知"}

_TITLE_AMT_RE = re.compile(r"(?:投资|预算|总投资|金额|中标价|合同额|约)?\s*(\d+(?:\.\d+)?)\s*(亿元|亿|万元|万)")
_GENERIC_SUBJECT_NOISE = re.compile(
    r"(?:物资|招标单|采购项目|采购单|公开招标|询价单|询比价|常规类合作伙伴|项目|合同|设备采购|及服务|研发与应用|集成应用|技术集成|实训基地|实训室)$"
)
_STOP_SUBJECTS = {
    "其他", "物资", "设备", "服务", "工程", "货物", "采购", "招标", "项目",
    "安装", "调试", "维修", "修理", "常规类合作伙伴", "合作伙伴",
}


def normalize_entity_key(name: Any) -> str:
    """Normalize whitespace, full-width brackets and case for dedup/matching keys."""
    if name in (None, ""):
        return ""
    s = str(name).strip()
    s = s.replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", " ", s).strip()
    if s.casefold() in _SENTINEL_STRINGS:
        return ""
    return s.casefold()


def normalize_date_str(value: Any, *, allow_countdown: bool = False) -> Tuple[str, Optional[str]]:
    """Normalize timestamps/date strings to YYYY-MM-DD and flag out-of-range dates.

    Returns ``(display_value, anomaly_reason_or_None)``.
    """
    if value in (None, "", [], {}):
        return "-", None
    now_year = dt.datetime.now().year

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        iv = int(value)
        # Unix epoch in milliseconds (e.g., 1724976000000) or seconds (>= 1e8)
        if abs(iv) >= 100_000_000_000:
            try:
                d = dt.datetime.fromtimestamp(iv / 1000.0)
                if 1950 <= d.year <= now_year + 5:
                    return d.strftime("%Y-%m-%d"), None
                return d.strftime("%Y-%m-%d"), f"时间戳年份异常({d.year})"
            except (OverflowError, OSError, ValueError):
                return "-", f"非法时间戳({iv})"
        if abs(iv) >= 100_000_000:
            try:
                d = dt.datetime.fromtimestamp(float(iv))
                if 1950 <= d.year <= now_year + 5:
                    return d.strftime("%Y-%m-%d"), None
                return d.strftime("%Y-%m-%d"), f"时间戳年份异常({d.year})"
            except (OverflowError, OSError, ValueError):
                return "-", f"非法时间戳({iv})"
        if allow_countdown:
            if iv < 0:
                return f"已截止 {abs(iv)} 天", f"直采截止倒计时已过期({iv}天)"
            if iv == 0:
                return "今日截止", None
            return f"剩余 {iv} 天", None
        return str(iv), f"日期字段为非时间戳整数({iv})"

    s = str(value).strip()
    if s.casefold() in _SENTINEL_STRINGS:
        return "-", None

    # Handle numeric string (countdown or unix epoch)
    if re.fullmatch(r"-?\d+", s):
        return normalize_date_str(int(s), allow_countdown=allow_countdown)

    m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", s)
    if m:
        y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1950 <= y <= now_year + 5) or not (1 <= mo <= 12) or not (1 <= da <= 31):
            return f"{y:04d}-{mo:02d}-{da:02d}", f"日期越界({s})"
        return f"{y:04d}-{mo:02d}-{da:02d}", None
    return s, None


def parse_clean_amount_wan(value: Any, *, zero_is_undisclosed: bool = True) -> Tuple[Optional[float], Optional[str]]:
    """Parse monetary value in 万元, flagging negative/sentinel/impossible amounts."""
    if value in (None, "", [], {}):
        return None, None
    if isinstance(value, dict):
        value = value.get("value") if value.get("value") not in (None, "") else value.get("amount")
    if value in (None, ""):
        return None, None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        f = float(value)
        if f < 0:
            return None, f"负金额异常({f})"
        if f == 0.0 and zero_is_undisclosed:
            return None, None
        return round(f, 4), None

    s = str(value).replace(",", "").strip()
    if s.casefold() in _SENTINEL_STRINGS:
        return None, None
    m = re.search(r"(-?\d+(?:\.\d+)?)", s)
    if not m:
        return None, None
    num = float(m.group(1))
    if num < 0:
        return None, f"负金额异常({s})"
    if num == 0.0 and zero_is_undisclosed:
        return None, None
    if "亿" in s:
        return round(num * 10000.0, 4), None
    if "万" in s:
        return round(num, 4), None
    if "元" in s:
        return round(num / 10000.0, 4), None
    return round(num, 4), None


def detect_title_amount_mismatch(title: str, amount_wan: Optional[float]) -> Optional[str]:
    """Flag severe order-of-magnitude discrepancy between title text and structured amount."""
    if not title or amount_wan is None or amount_wan <= 0:
        return None
    m = _TITLE_AMT_RE.search(title)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    title_wan = val * 10000.0 if "亿" in unit else val
    if title_wan <= 0:
        return None
    ratio = title_wan / amount_wan
    # E.g. title says "投资155亿元" (1,550,000万) while structured amount says 0.02万
    if ratio >= 500.0 or ratio <= 0.002:
        return (
            f"标题提及约{val:g}{unit}，接口结构化金额仅{amount_wan:,.2f}万元"
            f"（量级相差{max(ratio, 1.0/ratio):,.0f}倍，已保留原值并在均值/异常统计中标注）"
        )
    return None


def _extract_first_buyer(item: Mapping[str, Any]) -> str:
    for k in ("purchasingBidderList", "biddingPurchasingInfoList"):
        lst = item.get(k)
        if isinstance(lst, list):
            for el in lst:
                if isinstance(el, Mapping) and el.get("name"):
                    return str(el["name"]).strip()
                if isinstance(el, str) and el.strip():
                    return el.strip()
    return ""


def clean_bidding_items(
    items: Sequence[Any],
    *,
    dataset_label: str = "招投标明细",
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Deduplicate raw bidding items, normalize dates, and detect amount/date anomalies."""
    raw_count = 0
    seen_ids: set[str] = set()
    seen_sigs: set[Tuple[str, str, str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    dedup_removed = 0
    anomalies: List[Dict[str, str]] = []

    for raw in items:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        item = dict(raw)

        bid_id = str(item.get("biddingId") or "").strip()
        title = str(item.get("title") or item.get("biddingAnncTitle") or "").strip()
        pub_raw = item.get("publishDate") if item.get("publishDate") not in (None, "") else item.get("biddingPublishTime")
        pub_norm, pub_err = normalize_date_str(pub_raw)
        if pub_norm != "-":
            if "publishDate" in item or "biddingPublishTime" not in item:
                item["publishDate"] = pub_norm
            if "biddingPublishTime" in item:
                item["biddingPublishTime"] = pub_norm
        if pub_err:
            anomalies.append({"dataset": dataset_label, "item": title[:40] or bid_id or "-", "issue": pub_err})

        end_raw = item.get("endDate") if item.get("endDate") not in (None, "") else item.get("biddingEndTime")
        if end_raw not in (None, ""):
            end_norm, end_err = normalize_date_str(end_raw)
            if end_norm != "-":
                if "endDate" in item:
                    item["endDate"] = end_norm
                if "biddingEndTime" in item:
                    item["biddingEndTime"] = end_norm
            if end_err:
                anomalies.append({"dataset": dataset_label, "item": title[:40] or bid_id or "-", "issue": end_err})

        info_type = str(item.get("infoType") or item.get("biddingInfoType") or "").strip()
        buyer = _extract_first_buyer(item)
        sig = (normalize_entity_key(title), pub_norm, info_type.casefold(), normalize_entity_key(buyer))

        if (bid_id and bid_id in seen_ids) or (title and sig in seen_sigs):
            dedup_removed += 1
            continue
        if bid_id:
            seen_ids.add(bid_id)
        if title:
            seen_sigs.add(sig)

        amt_raw = (
            item.get("projectAmount")
            if item.get("projectAmount") not in (None, "")
            else item.get("biddingProjectAmount") or item.get("projectAmountValue")
        )
        amt_wan, amt_err = parse_clean_amount_wan(amt_raw, zero_is_undisclosed=True)
        if amt_err:
            anomalies.append({"dataset": dataset_label, "item": title[:40] or bid_id or "-", "issue": amt_err})
            item["_amount_anomaly"] = amt_err
        else:
            mismatch = detect_title_amount_mismatch(title, amt_wan)
            if mismatch:
                anomalies.append({"dataset": dataset_label, "item": title[:40] or bid_id or "-", "issue": mismatch})
                item["_amount_anomaly"] = mismatch

        cleaned.append(item)

    # Statistical IQR outlier audit across clean amounts
    valid_amts = []
    for it in cleaned:
        if it.get("_amount_anomaly"):
            continue
        a_raw = it.get("projectAmount") or it.get("biddingProjectAmount") or it.get("projectAmountValue")
        a_val, _ = parse_clean_amount_wan(a_raw)
        if a_val is not None:
            valid_amts.append(a_val)

    stats_summary: Dict[str, Any] = {
        "disclosed_amount_count": len(valid_amts),
        "sum_wan": round(sum(valid_amts), 2) if valid_amts else None,
        "mean_wan": round(statistics.mean(valid_amts), 2) if valid_amts else None,
        "median_wan": round(statistics.median(valid_amts), 2) if valid_amts else None,
    }
    if len(valid_amts) >= 6:
        qs = statistics.quantiles(valid_amts, n=4)
        iqr = qs[2] - qs[0]
        upper = qs[2] + 3.0 * iqr if iqr > 0 else qs[2] * 10.0
        extreme_cnt = sum(1 for v in valid_amts if v > upper and upper > 0)
        if extreme_cnt:
            stats_summary["extreme_high_count"] = extreme_cnt
            stats_summary["iqr_upper_fence_wan"] = round(upper, 2)

    audit = {
        "dataset": dataset_label,
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:10],
        "amount_stats": stats_summary,
    }
    return cleaned, audit


def clean_planned_items(items: Sequence[Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Deduplicate planned project records by ppId or (ppTitle, ppPublishTime)."""
    raw_count = 0
    seen_ids: set[str] = set()
    seen_sigs: set[Tuple[str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    dedup_removed = 0

    for raw in items:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        item = dict(raw)
        pid = str(item.get("ppId") or "").strip()
        title = str(item.get("ppTitle") or "").strip()
        pub, _ = normalize_date_str(item.get("ppPublishTime"))
        if pub != "-":
            item["ppPublishTime"] = pub
        sig = (normalize_entity_key(title), pub)
        if (pid and pid in seen_ids) or (title and sig in seen_sigs):
            dedup_removed += 1
            continue
        if pid:
            seen_ids.add(pid)
        if title:
            seen_sigs.add(sig)
        cleaned.append(item)

    return cleaned, {
        "dataset": "拟建项目",
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": len(cleaned),
        "anomaly_count": 0,
        "anomalies": [],
    }


def merge_case_variant_dist_rows(rows: Sequence[Mapping[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """Merge distribution rows differing only by ASCII case, whitespace or full-width brackets."""
    merged_order: List[str] = []
    buckets: Dict[str, Dict[str, Any]] = {}
    merged_count = 0

    for raw in rows:
        if not isinstance(raw, Mapping):
            continue
        label = str(raw.get("名称") or "-").strip()
        key = normalize_entity_key(label) or label
        cnt_raw = raw.get("数量")
        pct_raw = raw.get("占比")
        try:
            cnt_num = float(str(cnt_raw).replace(",", "").strip())
            cnt_is_num = True
        except (TypeError, ValueError):
            cnt_num = 0.0
            cnt_is_num = False
        try:
            pct_str = str(pct_raw).replace("%", "").replace(",", "").strip()
            pct_num = float(pct_str) if pct_str not in ("", "-") else None
        except (TypeError, ValueError):
            pct_num = None

        if key not in buckets:
            merged_order.append(key)
            buckets[key] = {
                "名称": label,
                "数量_num": cnt_num if cnt_is_num else None,
                "数量_raw": str(cnt_raw) if cnt_raw is not None else "-",
                "占比_num": pct_num,
                "占比_raw": str(pct_raw) if pct_raw is not None else "-",
                "merged": False,
            }
        else:
            merged_count += 1
            b = buckets[key]
            b["merged"] = True
            # Prefer label with uppercase acronym (e.g. AI over ai)
            if sum(1 for ch in label if ch.isupper()) > sum(1 for ch in b["名称"] if ch.isupper()):
                b["名称"] = label
            if b["数量_num"] is not None and cnt_is_num:
                b["数量_num"] += cnt_num
            if b["占比_num"] is not None and pct_num is not None:
                b["占比_num"] += pct_num

    out: List[Dict[str, Any]] = []
    for k in merged_order:
        b = buckets[k]
        if b["merged"]:
            cnt_disp = (
                str(int(b["数量_num"])) if b["数量_num"] is not None and float(b["数量_num"]).is_integer()
                else (f"{b['数量_num']:.2f}" if b["数量_num"] is not None else b["数量_raw"])
            )
            pct_disp = f"{b['占比_num']:.2f}" if b["占比_num"] is not None else b["占比_raw"]
        else:
            cnt_disp = b["数量_raw"]
            pct_disp = b["占比_raw"]
        out.append({"名称": b["名称"], "数量": cnt_disp, "占比": pct_disp})

    out.sort(
        key=lambda r: float(str(r.get("数量", "0")).replace(",", "")) if str(r.get("数量", "")).replace(",", "").replace(".", "", 1).isdigit() else -1.0,
        reverse=True,
    )
    return out, merged_count


def format_cycle_interval(interval_raw: Any, months_raw: Any) -> str:
    """Format biddingInterval (days or enum text) + months cleanly."""
    if interval_raw not in (None, "", "-"):
        s = str(interval_raw).strip()
        if re.fullmatch(r"\d+(?:\.\d+)?", s):
            days = int(round(float(s)))
            if days <= 0:
                return "高频/同日多批次"
            if months_raw not in (None, "", "-"):
                try:
                    m = float(months_raw)
                    if m >= 0.1:
                        return f"每 {days} 天（约 {m:.1f} 个月）"
                except (TypeError, ValueError):
                    pass
            return f"每 {days} 天"
        return s
    if months_raw not in (None, "", "-"):
        try:
            m = float(months_raw)
            if m > 0:
                return f"约 {m:.1f} 个月"
        except (TypeError, ValueError):
            pass
    return "-"


def derive_product_keywords(
    *,
    win_subject: Sequence[Mapping[str, Any]] = (),
    tender_subject: Sequence[Mapping[str, Any]] = (),
    proc_product: Sequence[Mapping[str, Any]] = (),
    raw_items: Sequence[Mapping[str, Any]] = (),
    explicit_keywords: Sequence[str] = (),
    max_keywords: int = 2,
) -> List[str]:
    """Derive concise, high-signal product/subject keywords for direct-purchase & opportunity matching.

    Prevents passing a company full name (e.g., ``深圳市汇川技术股份有限公司``)
    to product-keyword search APIs such as ``bid_bigdata_purchase_search``.
    """
    cleaned_explicit = [str(k).strip() for k in explicit_keywords if str(k).strip()]
    if cleaned_explicit:
        return list(dict.fromkeys(cleaned_explicit))[:max_keywords]

    candidates: List[Tuple[int, str]] = []

    def _clean_term(raw: str) -> str:
        t = str(raw or "").strip()
        t = re.sub(r"[\(（\[【][^\)）\]】]{1,12}[\)）\]】]", "", t).strip()
        t = _GENERIC_SUBJECT_NOISE.sub("", t).strip()
        t = _GENERIC_SUBJECT_NOISE.sub("", t).strip()
        return t

    # Priority 1: proc_product & tender_subject (usually crisp component/product nouns like 变频器, 伺服驱动器)
    for priority, rows in ((3, proc_product), (2, tender_subject), (1, win_subject)):
        for idx, row in enumerate(rows[:10]):
            if not isinstance(row, Mapping):
                continue
            raw_lbl = str(row.get("名称") or "").strip()
            term = _clean_term(raw_lbl)
            if not term or len(term) < 2 or term in _STOP_SUBJECTS:
                continue
            # Prefer crisp product terms (2–10 chars); long project titles get lower priority
            length_bonus = 2 if 2 <= len(term) <= 8 else (0 if len(term) <= 14 else -3)
            score = priority * 10 + length_bonus - idx
            candidates.append((score, term))

    # Fallback: subjectMatterList from raw bidding items
    if not candidates:
        subj_counts: Dict[str, int] = {}
        for it in raw_items:
            if not isinstance(it, Mapping):
                continue
            sml = it.get("subjectMatterList") or it.get("biddingSubjectMatter") or []
            if isinstance(sml, str):
                sml = [sml]
            for s in sml if isinstance(sml, list) else []:
                term = _clean_term(str(s))
                if 2 <= len(term) <= 10 and term not in _STOP_SUBJECTS:
                    subj_counts[term] = subj_counts.get(term, 0) + 1
        for term, cnt in sorted(subj_counts.items(), key=lambda x: (-x[1], len(x[0])))[:6]:
            candidates.append((cnt, term))

    candidates.sort(key=lambda x: (-x[0], len(x[1]), x[1]))
    out: List[str] = []
    seen_keys: set[str] = set()
    for _, term in candidates:
        k = normalize_entity_key(term)
        if not k or k in seen_keys:
            continue
        # Avoid near-duplicate substrings already selected
        if any(k in sk or sk in k for sk in seen_keys):
            continue
        seen_keys.add(k)
        out.append(term)
        if len(out) >= max_keywords:
            break
    return out


def clean_potential_items(
    raw_items: Sequence[Any],
    *,
    relevance_terms: Sequence[str] = (),
    strict_relevance: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Deduplicate, clean sentinel 0.0 amounts, and filter irrelevant market noise."""
    raw_count = 0
    seen: set[Tuple[str, str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    dedup_removed = 0
    noise_filtered = 0
    anomalies: List[Dict[str, str]] = []
    norm_terms = [normalize_entity_key(t) for t in relevance_terms if len(normalize_entity_key(t)) >= 2]

    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        item = dict(raw)
        ent = str(item.get("name") or "").strip()
        subj = str(item.get("subjectMatter") or "").strip()
        annc_id = str(item.get("latestBiddingAnncId") or "").strip()
        sig = (normalize_entity_key(ent), normalize_entity_key(subj), annc_id)
        if sig in seen:
            dedup_removed += 1
            continue
        seen.add(sig)

        # Zero sentinel handling for budget/volume (upstream sends 0.0 when undisclosed)
        if item.get("latestBiddingAmount") in (0, 0.0, "0", "0.0"):
            item["latestBiddingAmount"] = None
        if item.get("avgTotalVolume") in (0, 0.0, "0", "0.0"):
            item["avgTotalVolume"] = None

        # Interval sanity check
        iv = item.get("biddingInterval")
        if isinstance(iv, (int, float)) and iv == 0:
            anomalies.append({"dataset": "定期复购商机池", "item": ent[:30] or "-", "issue": "招标间隔为0天（同日多批次公告）"})

        if norm_terms:
            hay = normalize_entity_key(f"{ent} {subj} {item.get('latestBiddingTitle') or ''}")
            matched = [t for t in norm_terms if t in hay]
            if matched:
                item["_matched_terms"] = matched
            elif strict_relevance:
                noise_filtered += 1
                continue

        cleaned.append(item)

    return cleaned, {
        "dataset": "定期复购商机池",
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "noise_filtered": noise_filtered,
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:6],
    }


def clean_purchase_items(raw_items: Sequence[Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Deduplicate direct-purchase items and normalize countdown endDate integers."""
    raw_count = 0
    seen_ids: set[str] = set()
    seen_sigs: set[Tuple[str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    dedup_removed = 0
    anomalies: List[Dict[str, str]] = []

    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        item = dict(raw)
        pid = str(item.get("purchaseId") or "").strip()
        title = str(item.get("title") or "").strip()
        pub, pub_err = normalize_date_str(item.get("publishDate"))
        if pub != "-":
            item["publishDate"] = pub
        if pub_err:
            anomalies.append({"dataset": "企业直采需求", "item": title[:35] or pid or "-", "issue": pub_err})

        end_disp, end_err = normalize_date_str(item.get("endDate"), allow_countdown=True)
        item["_end_date_display"] = end_disp
        if end_err:
            anomalies.append({"dataset": "企业直采需求", "item": title[:35] or pid or "-", "issue": end_err})

        sig = (normalize_entity_key(title), pub)
        if (pid and pid in seen_ids) or (title and sig in seen_sigs):
            dedup_removed += 1
            continue
        if pid:
            seen_ids.add(pid)
        if title:
            seen_sigs.add(sig)
        cleaned.append(item)

    return cleaned, {
        "dataset": "企业直采需求",
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }


def summarize_hygiene(audits: Sequence[Mapping[str, Any]], *, merged_dist_labels: int = 0) -> Dict[str, Any]:
    """Aggregate dataset-level cleaning audits into one report-level data_hygiene object."""
    raw_total = sum(int(a.get("raw_count") or 0) for a in audits)
    dedup_total = sum(int(a.get("dedup_removed") or 0) for a in audits)
    noise_total = sum(int(a.get("noise_filtered") or 0) for a in audits)
    clean_total = sum(int(a.get("clean_count") or 0) for a in audits)
    all_anomalies: List[Dict[str, str]] = []
    for a in audits:
        all_anomalies.extend(a.get("anomalies") or [])

    parts = [f"核查原始记录 {raw_total} 条，清洗后有效 {clean_total} 条"]
    if dedup_total:
        parts.append(f"去重剔除 {dedup_total} 条")
    if merged_dist_labels:
        parts.append(f"合并大小写/变体统计项 {merged_dist_labels} 组")
    if noise_total:
        parts.append(f"过滤全市场非相关噪音 {noise_total} 条")
    if all_anomalies:
        parts.append(f"标注日期/金额量级或截止异常 {len(all_anomalies)} 处")
    return {
        "raw_records": raw_total,
        "dedup_removed": dedup_total,
        "noise_filtered": noise_total,
        "clean_records": clean_total,
        "merged_dist_labels": merged_dist_labels,
        "anomaly_count": len(all_anomalies),
        "anomalies": all_anomalies[:10],
        "datasets": [dict(a) for a in audits],
        "summary_text": "；".join(parts) + "。",
    }
