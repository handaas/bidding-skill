#!/usr/bin/env python3
"""Data quality discovery, deduplication, anomaly detection & cleaning for bidding-skill.

Runs immediately after raw data retrieval and BEFORE statistical aggregation,
dual-portrait modeling, AI opportunity analysis, or deliverable rendering.
Never mutates or fabricates upstream proportions; records all discovered issues
and corresponding handling actions in ``data_hygiene`` (presented to users as
「数据问题发现以及处理方式」).
"""
from __future__ import annotations

import datetime as dt
import re
import statistics
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SENTINEL_STRINGS = {"", "-", "—", "--", "null", "none", "n/a", "na", "nil", "暂无", "无", "未知"}

_TITLE_AMT_RE = re.compile(r"(?:投资|预算|总投资|金额|中标价|合同额|约)?\s*(\d+(?:\.\d+)?)\s*(亿元|亿|万元|万)")
_GENERIC_SUBJECT_NOISE = re.compile(
    r"(?:物资|招标单|采购项目|采购单|公开招标|询价单|询比价|常规类合作伙伴|项目|合同|设备采购|及服务|研发与应用|集成应用|技术集成|实训基地|实训室)$"
)
_STOP_SUBJECTS = {
    "其他", "物资", "设备", "服务", "工程", "货物", "采购", "招标", "项目",
    "安装", "调试", "维修", "修理", "常规类合作伙伴", "合作伙伴",
}

# Lifecycle stage & boilerplate tokens stripped when grouping notices of the same project
_STAGE_SUFFIX_RE = re.compile(
    r"(?:中标结果公告|中标候选人公示|中标候选人公告|中标公示|中标公告|成交结果公告|成交公告|"
    r"评标结果公示|定标结果公示|公开招标公告|招标公告|采购公告|磋商公告|询价公告|竞价公告|"
    r"竞争性谈判公告|更正公告|变更公告|澄清公告|答疑公告|补遗公告|延期公告|流标公告|废标公告|"
    r"终止公告|重新招标公告|二次招标公告|资格预审公告|合同公告|结果公示|结果公告)"
)
_LOT_OR_ROUND_RE = re.compile(
    r"(?:[\(（\[【][^\)）\]】]{1,18}[\)）\]】]|第[一二三四五六七八九十\d]+(?:标段|包|批|次|期)|"
    r"[A-Za-z]?\d+标段|标段[一二三四五六七八九十\d]+|包[一二三四五六七八九十\d]+)"
)
_CORRECTIVE_STAGE_RE = re.compile(r"(更正|变更|澄清|答疑|补遗|延期|流标|废标|终止|取消)")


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


def normalize_project_core_title(title: Any) -> str:
    """Extract normalized project stem by stripping stage suffixes, lots and punctuation."""
    s = normalize_entity_key(title)
    if not s:
        return ""
    s = _LOT_OR_ROUND_RE.sub("", s)
    s = _STAGE_SUFFIX_RE.sub("", s)
    s = re.sub(r"[\s\-_:：,，。；;、\"'‘’“”《》【】\[\]\(\)]+", "", s)
    return s


def classify_notice_stage(info_type: str, title: str) -> str:
    """Classify notice lifecycle stage for multi-stage deduplication & grouping."""
    blob = f"{info_type} {title}"
    if _CORRECTIVE_STAGE_RE.search(blob):
        return "变更/更正/流标"
    if any(k in blob for k in ("中标结果", "中标公告", "成交公告", "成交结果", "定标", "合同公告")):
        return "中标/成交结果"
    if any(k in blob for k in ("候选人", "评标结果", "中标公示")):
        return "中标候选公示"
    if any(k in blob for k in ("招标", "采购", "磋商", "询价", "竞价", "谈判", "预审")):
        return "招标/采购公告"
    return "其他公告"


def _parse_iso_date(date_str: str) -> Optional[dt.date]:
    if not date_str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_str):
        return None
    try:
        return dt.date.fromisoformat(date_str)
    except ValueError:
        return None


def normalize_date_str(value: Any, *, allow_countdown: bool = False) -> Tuple[str, Optional[str]]:
    """Normalize timestamps/date strings to YYYY-MM-DD and flag out-of-range dates.

    Returns ``(display_value, anomaly_reason_or_None)``.
    """
    if value in (None, "", [], {}):
        return "-", None
    now_year = dt.datetime.now().year

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        iv = int(value)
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
    if ratio >= 500.0 or ratio <= 0.002:
        return (
            f"标题提及约{val:g}{unit}，结构化金额字段仅{amount_wan:,.2f}万元"
            f"（量级相差{max(ratio, 1.0/ratio):,.0f}倍，已保留原值并排除出金额均值/合计）"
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
    """Deduplicate raw bidding items, group same-project multi-stage/repost notices, and detect anomalies."""
    raw_count = 0
    seen_ids: set[str] = set()
    seen_sigs: set[Tuple[str, str, str, str]] = set()
    # Track (project_key, stage) -> list of dates to detect near-duplicate cross-platform reposts (±3 days)
    seen_repost_dates: Dict[Tuple[str, str, str], List[dt.date]] = {}
    # Track project_key -> list of (date, stage) for lifecycle multi-stage grouping (±45 days)
    project_groups: Dict[str, List[Tuple[Optional[dt.date], str]]] = {}

    cleaned: List[Dict[str, Any]] = []
    dedup_removed = 0
    repost_removed = 0
    lifecycle_grouped = 0
    corrective_count = 0
    anomalies: List[Dict[str, str]] = []

    for raw in items:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        item = dict(raw)

        bid_id = str(item.get("biddingId") or "").strip()
        proj_id = str(item.get("biddingProjectID") or "").strip()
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
        buyer_key = normalize_entity_key(buyer)
        stage = classify_notice_stage(info_type, title)
        core_title = normalize_project_core_title(title)
        pub_dt = _parse_iso_date(pub_norm)

        # 1. Exact duplicate check (same biddingId or exact title+date+type+buyer)
        sig = (normalize_entity_key(title), pub_norm, info_type.casefold(), buyer_key)
        if (bid_id and bid_id in seen_ids) or (title and sig in seen_sigs):
            dedup_removed += 1
            continue

        # 2. Near-duplicate cross-platform repost check: same project_code or identical core title (len>=8)
        #    + same buyer + same stage within ±3 days
        project_key = (
            f"code:{normalize_entity_key(proj_id)}"
            if proj_id and len(proj_id) >= 5
            else (f"title:{buyer_key}:{core_title[:36]}" if len(core_title) >= 8 else "")
        )
        if project_key and pub_dt is not None:
            rkey = (project_key, stage, buyer_key)
            prev_dates = seen_repost_dates.get(rkey, [])
            if any(abs((pub_dt - pd).days) <= 3 for pd in prev_dates):
                dedup_removed += 1
                repost_removed += 1
                continue
            seen_repost_dates.setdefault(rkey, []).append(pub_dt)

        if bid_id:
            seen_ids.add(bid_id)
        if title:
            seen_sigs.add(sig)

        # 3. Lifecycle multi-stage & corrective announcement tagging (keep record for traceability,
        #    but mark so cycle/project counts do not double-count the same project!)
        is_lifecycle_dup = False
        if project_key:
            prev_entries = project_groups.get(project_key, [])
            if prev_entries:
                if pub_dt is None or any(pd is None or abs((pub_dt - pd).days) <= 45 for pd, _ in prev_entries):
                    is_lifecycle_dup = True
                    lifecycle_grouped += 1
            project_groups.setdefault(project_key, []).append((pub_dt, stage))

        item["_notice_stage"] = stage
        item["_project_group_key"] = project_key or (f"id:{bid_id}" if bid_id else f"row:{raw_count}")
        item["_lifecycle_duplicate"] = is_lifecycle_dup
        if stage == "变更/更正/流标":
            corrective_count += 1
            item["_is_corrective"] = True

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

    valid_amts = []
    for it in cleaned:
        if it.get("_amount_anomaly") or it.get("_lifecycle_duplicate"):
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

    distinct_projects = len({str(it.get("_project_group_key") or i) for i, it in enumerate(cleaned)})
    audit = {
        "dataset": dataset_label,
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "repost_removed": repost_removed,
        "lifecycle_grouped": lifecycle_grouped,
        "corrective_count": corrective_count,
        "distinct_project_count": distinct_projects,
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
    seen_titles: set[str] = set()
    cleaned: List[Dict[str, Any]] = []
    dedup_removed = 0
    multi_approval_grouped = 0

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
        tk = normalize_entity_key(title)
        sig = (tk, pub)
        if (pid and pid in seen_ids) or (title and sig in seen_sigs):
            dedup_removed += 1
            continue
        if pid:
            seen_ids.add(pid)
        if title:
            seen_sigs.add(sig)
            if tk in seen_titles:
                multi_approval_grouped += 1
                item["_multi_stage_approval"] = True
            seen_titles.add(tk)
        cleaned.append(item)

    return cleaned, {
        "dataset": "拟建项目",
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "multi_approval_grouped": multi_approval_grouped,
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
                return "同日多批次（疑似非周期）"
            if days < 15:
                return f"间隔 {days} 天（疑似拆标/更正）"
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
    """Derive concise, high-signal product/subject keywords for direct-purchase & opportunity matching."""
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

    for priority, rows in ((3, proc_product), (2, tender_subject), (1, win_subject)):
        for idx, row in enumerate(rows[:10]):
            if not isinstance(row, Mapping):
                continue
            raw_lbl = str(row.get("名称") or "").strip()
            term = _clean_term(raw_lbl)
            if not term or len(term) < 2 or term in _STOP_SUBJECTS:
                continue
            length_bonus = 2 if 2 <= len(term) <= 8 else (0 if len(term) <= 14 else -3)
            score = priority * 10 + length_bonus - idx
            candidates.append((score, term))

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
        if any(k in sk or sk in k for sk in seen_keys):
            continue
        seen_keys.add(k)
        out.append(term)
        if len(out) >= max_keywords:
            break
    return out


def audit_potential_row(item: Mapping[str, Any], *, as_of: Optional[dt.date] = None) -> Dict[str, Any]:
    """Evaluate a potential-opportunity row for duplicate/abnormal-cycle distortion."""
    today = as_of or dt.date.today()
    flags: List[str] = []
    severity = "normal"  # normal | caution | distorted

    # 1. Interval sanity check
    iv = item.get("biddingInterval")
    iv_days: Optional[float] = None
    if isinstance(iv, (int, float)) and not isinstance(iv, bool):
        iv_days = float(iv)
    elif isinstance(iv, str) and re.fullmatch(r"\d+(?:\.\d+)?", iv.strip()):
        iv_days = float(iv.strip())

    months = item.get("biddingIntervalMonth")
    if months is None:
        months = item.get("bidding_interval_month")
    iv_months = float(months) if isinstance(months, (int, float)) and not isinstance(months, bool) else None

    if iv_days is not None and iv_days <= 0:
        flags.append("公开记录招标间隔为0天（同日多标段或重复转载公告误触发周期模型）")
        severity = "distorted"
    elif (iv_days is not None and iv_days < 15) or (iv_months is not None and 0 <= iv_months < 0.5):
        flags.append("测算间隔不足15天，高度疑似同一项目拆分标段、更正重发或跨平台重复采集")
        severity = "distorted"

    # 2. Recent 3 dates duplicate / clustered check
    recent_raw = item.get("recent3TimesDate") if "recent3TimesDate" in item else item.get("recent_3_dates")
    parsed_dates: List[dt.date] = []
    if isinstance(recent_raw, list):
        raw_date_tokens = [str(x).strip() for x in recent_raw if str(x).strip()]
    elif isinstance(recent_raw, str) and recent_raw.strip() not in ("", "-"):
        raw_date_tokens = [x.strip() for x in re.split(r"[、,，\s]+", recent_raw.strip()) if x.strip()]
    else:
        raw_date_tokens = []

    for tok in raw_date_tokens:
        norm_d, _ = normalize_date_str(tok)
        d_obj = _parse_iso_date(norm_d)
        if d_obj is not None:
            parsed_dates.append(d_obj)

    if len(parsed_dates) >= 2:
        unique_dates = sorted(set(parsed_dates))
        if len(unique_dates) < len(parsed_dates):
            flags.append(f"近期记录含同日重复公告（{len(parsed_dates)}条仅对应{len(unique_dates)}个独立日期），存在重复计数干扰")
            severity = "distorted"
        else:
            span_days = (unique_dates[-1] - unique_dates[0]).days
            if span_days <= 14:
                flags.append(f"近{len(unique_dates)}次公告集中于{span_days}天内，属短期集中发标或拆标而非稳定年度复购")
                severity = "distorted"
            elif len(unique_dates) >= 3:
                gaps = [(unique_dates[i] - unique_dates[i - 1]).days for i in range(1, len(unique_dates))]
                if (min(gaps) <= 3 and max(gaps) >= 15) or (min(gaps) <= 7 and max(gaps) >= 60):
                    flags.append(f"近3次公告间隔不均衡（最短 {min(gaps)} 天 vs 最长 {max(gaps)} 天），固定周期预测易产生偏差，建议人工复核")
                    if severity == "normal":
                        severity = "caution"

    # 3. Sample count sanity check
    cnt_raw = item.get("biddingCount") if "biddingCount" in item else item.get("bidding_count")
    try:
        cnt_val = int(cnt_raw)
    except (TypeError, ValueError):
        cnt_val = None
    if cnt_val is not None and cnt_val <= 2:
        flags.append(f"历史仅{cnt_val}次招标样本，样本量偏少，周期外推置信度有限")
        if severity == "normal":
            severity = "caution"

    # 4. Predicted next purchase date staleness check
    next_raw = item.get("nextPurchaseDate") if "nextPurchaseDate" in item else item.get("next_purchase_date")
    next_norm, _ = normalize_date_str(next_raw)
    next_dt = _parse_iso_date(next_norm)
    if next_dt is not None:
        days_diff = (next_dt - today).days
        if days_diff < -90:
            flags.append(f"推算采购窗口（{next_norm}）已过期 {abs(days_diff)} 天且未见新一轮公告，可能已停采或转入非公开渠道")
            if severity == "normal":
                severity = "caution"
        elif days_diff < 0 and severity == "distorted":
            flags.append(f"预测日期（{next_norm}）与同日重复发标叠加，预测结果不可直接采信")

    if severity == "distorted":
        credibility = "低可信（疑似异常/重复干扰）"
    elif severity == "caution":
        credibility = "中可信（需人工复核）"
    else:
        credibility = "高可信（周期规律较稳健）"

    return {
        "severity": severity,
        "credibility": credibility,
        "flags": flags,
        "is_distorted": severity == "distorted",
    }


def clean_potential_items(
    raw_items: Sequence[Any],
    *,
    relevance_terms: Sequence[str] = (),
    strict_relevance: bool = False,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Deduplicate, clean sentinel 0.0 amounts, audit cycle anomalies, and filter irrelevant noise."""
    raw_count = 0
    seen: set[Tuple[str, str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    dedup_removed = 0
    noise_filtered = 0
    distorted_count = 0
    anomalies: List[Dict[str, str]] = []
    norm_terms = [normalize_entity_key(t) for t in relevance_terms if len(normalize_entity_key(t)) >= 2]

    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        item = dict(raw)
        ent = str(item.get("name") or item.get("enterpriseName") or item.get("enterprise") or "").strip()
        raw_sm = item.get("subjectMatter")
        if raw_sm in (None, "", []):
            raw_sm = item.get("subjectMatterList")
        if isinstance(raw_sm, list):
            subj = "、".join(str(x).strip() for x in raw_sm if str(x).strip())
        else:
            subj = str(raw_sm or "").strip()
        annc_id = str(item.get("latestBiddingAnncId") or "").strip()
        sig = (normalize_entity_key(ent), normalize_entity_key(subj), annc_id)
        if sig in seen and any(sig):
            dedup_removed += 1
            continue
        seen.add(sig)

        if item.get("latestBiddingAmount") in (0, 0.0, "0", "0.0"):
            item["latestBiddingAmount"] = None
        if item.get("avgTotalVolume") in (0, 0.0, "0", "0.0"):
            item["avgTotalVolume"] = None

        if norm_terms:
            hay = normalize_entity_key(f"{ent} {subj} {item.get('latestBiddingTitle') or item.get('latestBiddingAnncTitle') or ''}")
            matched = [t for t in norm_terms if t in hay]
            if matched:
                item["_matched_terms"] = matched
            elif strict_relevance:
                noise_filtered += 1
                continue

        audit_res = audit_potential_row(item)
        item["_opportunity_audit"] = audit_res
        item["_is_distorted"] = bool(audit_res["is_distorted"])
        item["_credibility_level"] = str(audit_res["credibility"])
        if audit_res["flags"]:
            if audit_res["is_distorted"]:
                distorted_count += 1
            anomalies.append({
                "dataset": "潜在复购商机线索",
                "item": ent[:30] or "-",
                "issue": "；".join(audit_res["flags"][:2]),
            })

        cleaned.append(item)

    return cleaned, {
        "dataset": "潜在复购商机线索",
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "noise_filtered": noise_filtered,
        "distorted_count": distorted_count,
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }


def clean_purchase_items(raw_items: Sequence[Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Deduplicate direct-purchase items, normalize countdown endDate, and flag expired leads."""
    raw_count = 0
    seen_ids: set[str] = set()
    seen_sigs: set[Tuple[str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    dedup_removed = 0
    expired_count = 0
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

        raw_end = item.get("endDate") if item.get("endDate") not in (None, "") else item.get("purchaseEndTime")
        end_disp, end_err = normalize_date_str(raw_end, allow_countdown=True)
        item["_end_date_display"] = end_disp
        is_expired = False
        expired_days = 0
        if isinstance(raw_end, (int, float)) and not isinstance(raw_end, bool) and int(raw_end) < 0:
            is_expired = True
            expired_days = abs(int(raw_end))
        elif isinstance(raw_end, str) and re.fullmatch(r"-\d+", raw_end.strip()):
            is_expired = True
            expired_days = abs(int(raw_end.strip()))
        else:
            ed_obj = _parse_iso_date(end_disp)
            if ed_obj is not None and ed_obj < dt.date.today():
                is_expired = True
                expired_days = (dt.date.today() - ed_obj).days

        item["_is_expired"] = is_expired
        item["_expired_days"] = expired_days
        if is_expired:
            expired_count += 1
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
        "expired_count": expired_count,
        "active_count": max(0, len(cleaned) - expired_count),
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }


def summarize_hygiene(audits: Sequence[Mapping[str, Any]], *, merged_dist_labels: int = 0) -> Dict[str, Any]:
    """Aggregate dataset-level cleaning audits into reader-friendly 「数据问题发现以及处理方式」."""
    raw_total = sum(int(a.get("raw_count") or 0) for a in audits)
    dedup_total = sum(int(a.get("dedup_removed") or 0) for a in audits)
    repost_total = sum(int(a.get("repost_removed") or 0) for a in audits)
    lifecycle_total = sum(int(a.get("lifecycle_grouped") or 0) for a in audits)
    corrective_total = sum(int(a.get("corrective_count") or 0) for a in audits)
    noise_total = sum(int(a.get("noise_filtered") or 0) for a in audits)
    distorted_total = sum(int(a.get("distorted_count") or 0) for a in audits)
    expired_total = sum(int(a.get("expired_count") or 0) for a in audits)
    clean_total = sum(int(a.get("clean_count") or 0) for a in audits)
    all_anomalies: List[Dict[str, str]] = []
    for a in audits:
        all_anomalies.extend(a.get("anomalies") or [])

    amount_anomalies = [x for x in all_anomalies if "金额" in str(x.get("issue") or "")]
    date_anomalies = [x for x in all_anomalies if "日期" in str(x.get("issue") or "") or "时间戳" in str(x.get("issue") or "")]

    findings_and_actions: List[Dict[str, str]] = []
    if dedup_total or lifecycle_total or corrective_total:
        detail_bits = []
        if dedup_total:
            detail_bits.append(f"完全/近重复公告 {dedup_total} 条" + (f"（含跨平台近似转载 {repost_total} 条）" if repost_total else ""))
        if lifecycle_total:
            detail_bits.append(f"同项目多阶段公告（招标/更正/候选/中标）{lifecycle_total} 条")
        if corrective_total:
            detail_bits.append(f"变更/更正/流标类公告 {corrective_total} 条")
        findings_and_actions.append({
            "问题类型": "重复公告与同项目多阶段拆分",
            "发现情况": "检出" + "、".join(detail_bits) + "，若直接按条数统计易虚增频次并误导复购周期预测。",
            "处理方式": "完全及近似重复转载已剔除；同项目多阶段公告保留原始追溯记录，但在项目数统计、金额合计及复购周期推算中按唯一项目归组，不重复计数。",
        })
    if distorted_total:
        ex_items = "、".join([
            str(x.get("item") or "-")
            for x in all_anomalies
            if x.get("dataset") == "潜在复购商机线索"
        ][:3])
        findings_and_actions.append({
            "问题类型": "异常周期与重复发标导致的预测失真",
            "发现情况": f"发现 {distorted_total} 条潜在复购线索存在 0 天/不足 15 天超短间隔或同日重复公告（如 {ex_items or '同日多标段记录'}），原始预测窗口明显失真。",
            "处理方式": "自动标记为「低可信（疑似异常/重复干扰）」，从高优先推荐清单中排除，仅保留在异常排雷区供人工复核。",
        })
    if expired_total:
        findings_and_actions.append({
            "问题类型": "已过期历史直采线索",
            "发现情况": f"发现 {expired_total} 条企业直采线索已超过报名截止时间，已不具备当前投标时效性。",
            "处理方式": "与在期有效直采线索彻底分离，不计入近期可跟进商机，仅在历史参考中留痕提示。",
        })
    if amount_anomalies:
        sample_issue = amount_anomalies[0].get("issue", "")
        findings_and_actions.append({
            "问题类型": "金额量级背离或异常值",
            "发现情况": f"检出 {len(amount_anomalies)} 处金额异常（典型案例：{amount_anomalies[0].get('item', '-')} — {sample_issue}）。",
            "处理方式": "原始字段值完整保留便于核对原文，同时将其排除出均值与总额统计，避免单条极端错误拉偏整体金额指标。",
        })
    if noise_total:
        findings_and_actions.append({
            "问题类型": "非相关泛行业噪音",
            "发现情况": f"潜在商机检索中混入 {noise_total} 条与目标企业核心业务及主营标的关联度低的跨行业记录。",
            "处理方式": "结合企业核心标的词与业务范围过滤非相关噪音，仅保留与主业匹配的商机进入研判池。",
        })
    if merged_dist_labels:
        findings_and_actions.append({
            "问题类型": "标的/分类命名大小写与全半角不统一",
            "发现情况": f"统计分布中存在 {merged_dist_labels} 组仅因大小写或括号差异被拆散的同类名称（如 AI 与 ai）。",
            "处理方式": "统一归一化合并计数与占比，保证标的集中度与品类结构准确。",
        })
    if date_anomalies:
        findings_and_actions.append({
            "问题类型": "非标准日期格式或日期越界",
            "发现情况": f"发现 {len(date_anomalies)} 处异常时间戳或越界日期字段。",
            "处理方式": "统一规范为 YYYY-MM-DD 标准格式，越界记录单独标注不参与时间序列趋势比较。",
        })
    if not findings_and_actions:
        findings_and_actions.append({
            "问题类型": "数据完整性核查",
            "发现情况": f"已核查全部 {raw_total} 条原始记录，未发现重复转载、异常周期预测或金额量级背离问题。",
            "处理方式": "全量有效记录（{clean_total} 条）直接纳入双侧画像与机会研判；未披露金额统一标注为“-”且不按 0 处理。".format(clean_total=clean_total),
        })

    parts = [f"共核查原始记录 {raw_total} 条，有效可用 {clean_total} 条"]
    if dedup_total:
        parts.append(f"剔除重复/转载 {dedup_total} 条")
    if lifecycle_total:
        parts.append(f"同项目多阶段归组 {lifecycle_total} 条")
    if distorted_total:
        parts.append(f"拦截异常/重复周期预测 {distorted_total} 条")
    if expired_total:
        parts.append(f"分离已过期直采 {expired_total} 条")
    if merged_dist_labels:
        parts.append(f"合并变体标签 {merged_dist_labels} 组")
    if noise_total:
        parts.append(f"过滤非相关噪音 {noise_total} 条")
    if amount_anomalies:
        parts.append(f"隔离金额量级异常 {len(amount_anomalies)} 处")

    return {
        "section_title": "数据问题发现以及处理方式",
        "raw_records": raw_total,
        "dedup_removed": dedup_total,
        "repost_removed": repost_total,
        "lifecycle_grouped": lifecycle_total,
        "corrective_count": corrective_total,
        "noise_filtered": noise_total,
        "distorted_opportunities": distorted_total,
        "expired_purchases": expired_total,
        "clean_records": clean_total,
        "merged_dist_labels": merged_dist_labels,
        "anomaly_count": len(all_anomalies),
        "anomalies": all_anomalies[:10],
        "findings_and_actions": findings_and_actions,
        "datasets": [dict(a) for a in audits],
        "summary_text": "；".join(parts) + "。",
    }
