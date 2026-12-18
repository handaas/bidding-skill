#!/usr/bin/env python3
"""L3 domain-internal + L4 cross-MCP bidding forensics engine (repeat winners, equity ties & collusion clues)."""
from __future__ import annotations

import datetime as dt
import itertools
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


_CANDIDATE_LINE_RE = re.compile(
    r"(?:第一|第二|第三|第[12345一二三四五])?(?:中标候选人|成交候选人|中标供应商|成交供应商|中标人|投标人|入围供应商)[名称单位]*[:：]\s*([^，。,;\n\r()（）]{4,48})"
)
_CORP_NAME_RE = re.compile(r"[\u4e00-\u9fa5A-Za-z0-9()（）]{4,40}(?:有限公司|股份有限公司|集团|研究院|研究所|大学|学院|医院|中心)")
_MASKED_PHONE_RE = re.compile(r"\*")
_GENERIC_MAIL_DOMAINS = {"qq.com", "163.com", "126.com", "sina.com", "gmail.com", "hotmail.com", "foxmail.com", "139.com", "yeah.net"}
_GENERIC_SHAREHOLDERS = {"-", "", "国有资产监督管理委员会", "国务院国有资产监督管理委员会", "财政部", "香港中央结算有限公司", "全国社会保障基金理事会"}
_THRESHOLDS_WAN = (100.0, 200.0, 400.0)


def _s(v: Any, default: str = "") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split())


def _parse_date(val: Any) -> Optional[dt.date]:
    s = _s(val)
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _parse_amt_wan(val: Any) -> Optional[float]:
    if val in (None, "", "-", "—", []) or isinstance(val, bool):
        return None
    if isinstance(val, dict):
        return _parse_amt_wan(val.get("value") or val.get("amount"))
    if isinstance(val, (int, float)):
        return float(val) if val > 0 else None
    text = str(val).replace(",", "").strip()
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if not m:
        return None
    num = float(m.group(1))
    if "亿" in text:
        num *= 10000.0
    elif "元" in text and "万" not in text:
        num /= 10000.0
    return num if num > 0 else None


def _names_from_org_list(val: Any) -> List[str]:
    names: List[str] = []
    if isinstance(val, list):
        for item in val:
            if isinstance(item, Mapping):
                n = _s(item.get("name") or item.get("enterpriseName"))
                if n and n != "-":
                    names.append(n)
            elif isinstance(item, str) and item.strip() and item.strip() != "-":
                names.append(item.strip())
    return list(dict.fromkeys(names))


def _contacts_from_org_list(val: Any) -> List[str]:
    out: List[str] = []
    if not isinstance(val, list):
        return out
    for item in val:
        if not isinstance(item, Mapping):
            continue
        for c in (item.get("contact") or []):
            if isinstance(c, Mapping):
                v = _s(c.get("contact") or c.get("phone"))
                if v and not _MASKED_PHONE_RE.search(v) and len(v) >= 7:
                    out.append(v)
    return out


def _extract_candidates_from_text(text: str) -> List[str]:
    if not text:
        return []
    found: List[str] = []
    for m in _CANDIDATE_LINE_RE.finditer(text):
        seg = m.group(1).strip()
        cm = _CORP_NAME_RE.search(seg)
        if cm:
            found.append(cm.group(0))
        elif len(seg) >= 4:
            found.append(seg)
    return list(dict.fromkeys(found))


def _norm_addr(addr: str) -> str:
    s = _s(addr)
    if s in ("", "-"):
        return ""
    s = re.sub(r"[\s,，;；\-_()（）]", "", s)
    return s if len(s) >= 10 else ""


def _max_streak(years: Iterable[int]) -> Tuple[int, str]:
    ys = sorted(set(years))
    if not ys:
        return 0, "-"
    best = cur = 1
    for i in range(1, len(ys)):
        if ys[i] == ys[i - 1] + 1:
            cur += 1
            best = max(best, cur)
        else:
            cur = 1
    span = f"{ys[0]}–{ys[-1]}" if len(ys) > 1 else str(ys[0])
    return best, f"{span}（连中 {best} 年）" if best >= 2 else span


def select_probe_targets(
    raw_items: Sequence[Mapping[str, Any]],
    subject_name: str,
    search_mode: bool,
    *,
    max_entities: int = 10,
) -> List[str]:
    """Rank core counterparties (buyers, winners, co-bidders) for L4 cross-MCP probing."""
    scores: Dict[str, int] = {}
    if not search_mode and subject_name and subject_name != "-":
        scores[subject_name] = 1000

    for item in raw_items:
        buyers = _names_from_org_list(item.get("biddingPurchasingInfoList")) or _names_from_org_list(item.get("purchasingBidderList"))
        winners = _names_from_org_list(item.get("biddingWinningInfoList")) or _names_from_org_list(item.get("winningBidderList"))
        cands = _extract_candidates_from_text(_s(item.get("contentExcerpt") or item.get("biddingContent")))
        for b in buyers:
            scores[b] = scores.get(b, 0) + 4
        for w in winners:
            scores[w] = scores.get(w, 0) + (5 if w != subject_name else 1)
        for c in cands:
            scores[c] = scores.get(c, 0) + 3

    ranked = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    return [name for name, _ in ranked[:max_entities]]


def _compare_pair(
    a_name: str,
    b_name: str,
    p_a: Mapping[str, Any],
    p_b: Mapping[str, Any],
) -> List[Dict[str, str]]:
    """Compare two probed enterprise profiles for direct/indirect equity, controller, exec & contact overlap."""
    clues: List[Dict[str, str]] = []
    if not a_name or not b_name or a_name == b_name:
        return clues

    holders_a = {str(h.get("name")): h for h in (p_a.get("holders") or []) if h.get("name")}
    holders_b = {str(h.get("name")): h for h in (p_b.get("holders") or []) if h.get("name")}
    hid_a = {str(h.get("holder_id")): h for h in (p_a.get("holders") or []) if h.get("holder_id")}
    hid_b = {str(h.get("holder_id")): h for h in (p_b.get("holders") or []) if h.get("holder_id")}

    # 1. Direct shareholding (B in A's graph or A in B's graph)
    if b_name in holders_a:
        h = holders_a[b_name]
        clues.append({
            "kind": "直接股权穿透",
            "severity": "高关注",
            "chain": f"{b_name} ─[L{h['level']}: {h['ratio_display']}]→ {a_name}",
            "detail": f"{b_name} 在 {a_name} 穿透图谱中任 L{h['level']} 股东（持股 {h['ratio_display']}）",
        })
    elif a_name in holders_b:
        h = holders_b[a_name]
        clues.append({
            "kind": "直接股权穿透",
            "severity": "高关注",
            "chain": f"{a_name} ─[L{h['level']}: {h['ratio_display']}]→ {b_name}",
            "detail": f"{a_name} 在 {b_name} 穿透图谱中任 L{h['level']} 股东（持股 {h['ratio_display']}）",
        })

    # 2. Shared 1..4 level shareholder or actual controller (by holderId first, then exact name)
    matched_shared: set[str] = set()
    for hid, ha in hid_a.items():
        if hid in hid_b:
            hb = hid_b[hid]
            sname = str(ha.get("name"))
            if sname in _GENERIC_SHAREHOLDERS:
                continue
            matched_shared.add(sname)
            ctrl_note = "（同为实际控制人）" if (ha.get("is_controller") or hb.get("is_controller")) else ""
            clues.append({
                "kind": "间接共同股东/实控人" if (ha.get("is_controller") or hb.get("is_controller")) else "多级股权共同股东",
                "severity": "高关注",
                "chain": f"{a_name} ←[L{ha['level']}: {ha['ratio_display']}]← {sname}{ctrl_note} →[L{hb['level']}: {hb['ratio_display']}]→ {b_name}",
                "detail": f"双方均穿透至同一股东/实控人「{sname}」（holderId 一致）",
            })

    for sname, ha in holders_a.items():
        if sname in matched_shared or sname in _GENERIC_SHAREHOLDERS or len(sname) < 2:
            continue
        if sname in holders_b:
            hb = holders_b[sname]
            # Natural person short names without holderId are only treated as strong if >=2 chars and controller/L1
            is_natural = "自然人" in str(ha.get("type") or "")
            if is_natural and not (ha.get("is_controller") or hb.get("is_controller") or ha.get("level") == 1 or hb.get("level") == 1):
                continue
            ctrl_note = "（共同实际控制人）" if (ha.get("is_controller") or hb.get("is_controller")) else ""
            clues.append({
                "kind": "多级股权共同股东" + ("/实控人" if ctrl_note else ""),
                "severity": "高关注" if (ctrl_note or not is_natural) else "中关注",
                "chain": f"{a_name} ←[L{ha['level']}: {ha['ratio_display']}]← {sname}{ctrl_note} →[L{hb['level']}: {hb['ratio_display']}]→ {b_name}",
                "detail": f"4级股权图谱共同上溯至「{sname}」",
            })

    # 3. Shared legal rep or executives
    execs_a = {str(e.get("name")): str(e.get("position")) for e in (p_a.get("executives") or []) if e.get("name")}
    execs_b = {str(e.get("name")): str(e.get("position")) for e in (p_b.get("executives") or []) if e.get("name")}
    shared_execs = sorted(set(execs_a) & set(execs_b))
    if shared_execs:
        desc = "、".join(f"{n}({execs_a[n]} / {execs_b[n]})" for n in shared_execs[:4])
        clues.append({
            "kind": "董监高/法代交叉任职",
            "severity": "高关注",
            "chain": f"{a_name} ⇄[人员交叉: {', '.join(shared_execs[:3])}]⇄ {b_name}",
            "detail": f"双方存在重合关键人员：{desc}（同名自然人需结合身份证号/实控人复核）",
        })

    # 4. Shared registered address / non-masked phone / enterprise email domain
    addr_a, addr_b = _norm_addr(str(p_a.get("address") or "")), _norm_addr(str(p_b.get("address") or ""))
    if addr_a and addr_b and addr_a == addr_b:
        clues.append({
            "kind": "注册地址高度重合",
            "severity": "中关注",
            "chain": f"{a_name} ⇄[同注册地址]⇄ {b_name}",
            "detail": f"工商注册地址归一化一致：{p_a.get('address')}",
        })
    phones_a = {p for p in (p_a.get("phones") or []) if not _MASKED_PHONE_RE.search(p) and len(p) >= 7}
    phones_b = {p for p in (p_b.get("phones") or []) if not _MASKED_PHONE_RE.search(p) and len(p) >= 7}
    if phones_a & phones_b:
        clues.append({
            "kind": "工商联系电话重合",
            "severity": "高关注",
            "chain": f"{a_name} ⇄[同电话: {', '.join(sorted(phones_a & phones_b)[:2])}]⇄ {b_name}",
            "detail": "双方公开工商联系电话完全一致",
        })
    dom_a = {e.split("@", 1)[1].lower() for e in (p_a.get("emails") or []) if "@" in e} - _GENERIC_MAIL_DOMAINS
    dom_b = {e.split("@", 1)[1].lower() for e in (p_b.get("emails") or []) if "@" in e} - _GENERIC_MAIL_DOMAINS
    if dom_a & dom_b:
        clues.append({
            "kind": "企业邮箱域名重合",
            "severity": "中关注",
            "chain": f"{a_name} ⇄[同域: {', '.join(sorted(dom_a & dom_b))}]⇄ {b_name}",
            "detail": "双方公开企业邮箱域名一致（非公共免费邮箱）",
        })
    return clues


_GROUP_PARENT_TOKENS = (
    "集团", "控股", "总公司", "国资", "股份", "中国建筑", "中国中铁", "中国铁建",
    "中国交建", "中国电建", "中国能建", "中国中冶", "中国石油", "中国石化", "中国海油",
    "中国移动", "中国电信", "中国联通", "国家电网", "南方电网", "华润", "保利", "招商局",
    "中粮", "中核", "航天", "航空工业", "兵器", "船舶", "五矿",
)


def _ratio_ge_50(ratio_display: str) -> bool:
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", str(ratio_display or ""))
    return bool(m and float(m.group(1)) >= 50.0)


def _classify_bidder_clue(
    a: str,
    b: str,
    pa: Mapping[str, Any],
    pb: Mapping[str, Any],
    clue: Mapping[str, Any],
) -> Dict[str, str]:
    """Separate group-internal affiliated bids (§34) from external hidden-link collusion clues."""
    kind = str(clue.get("kind") or "")
    detail = str(clue.get("detail") or "")
    sev = str(clue.get("severity") or "中关注")

    is_equity_kind = any(k in kind for k in ("直接股权穿透", "共同股东", "实控人"))
    ha_map = {str(h.get("name") or ""): h for h in (pa.get("holders") or []) if h.get("name")}
    hb_map = {str(h.get("name") or ""): h for h in (pb.get("holders") or []) if h.get("name")}
    shared_parents = set(ha_map) & set(hb_map)

    same_group_parent = ""
    direct_control = kind == "直接股权穿透"
    both_l1_controlled = False
    for sp in shared_parents:
        ha, hb = ha_map[sp], hb_map[sp]
        is_corp_parent = any(tok in sp for tok in _GROUP_PARENT_TOKENS) or ("自然人" not in str(ha.get("type") or "") and len(sp) >= 6)
        if is_corp_parent and (ha.get("level") == 1 or hb.get("level") == 1 or ha.get("is_controller") or hb.get("is_controller")):
            same_group_parent = sp
            if (_ratio_ge_50(ha.get("ratio_display")) or ha.get("is_controller")) and (
                _ratio_ge_50(hb.get("ratio_display")) or hb.get("is_controller")
            ):
                both_l1_controlled = True
            break

    shared_prefix = (len(a) >= 4 and len(b) >= 4 and a[:2] == b[:2] and a[:2] in ("中建", "中铁", "中交", "中电", "中冶", "中核", "中化", "华润", "保利", "招商", "国电", "华能", "大唐", "华电"))

    if is_equity_kind and (same_group_parent or (direct_control and shared_prefix)):
        if direct_control:
            return {
                "category": "集团内关联单位同标",
                "clue_type": "集团内直接控股/管理关联同标（《招投标法实施条例》第34条核查）",
                "severity": "合规核查(控股/管理)",
                "detail": (
                    f"{detail}；对照《招标投标法实施条例》第34条，存在直接控股或管理关系的不同单位"
                    "不得参加同一标段或未划分标段的同一项目投标，须核验是否分属不同标段或经批准联合体。"
                ),
            }
        if both_l1_controlled:
            return {
                "category": "集团内关联单位同标",
                "clue_type": "同集团控股兄弟单位同标（《招投标法实施条例》第34条核查）",
                "severity": "合规核查(集团关联)",
                "detail": (
                    f"{detail}；双方同受「{same_group_parent}」控股/实际控制，须对照《招标投标法实施条例》第34条"
                    "区分是否属直接控股/管理关系、同一标段竞争或联合体投标，勿直接等同于外部围串标。"
                ),
            }
        return {
            "category": "集团内关联单位同标",
            "clue_type": "同集团关联单位同标（需核查标段与联合体）",
            "severity": "合规核查(集团关联)",
            "detail": (
                f"{detail}；双方共同上溯至集团主体「{same_group_parent}」，"
                "建议核查投标标段划分及联合体协议，单独归类管理，避免与外部隐蔽串标混淆。"
            ),
        }

    return {
        "category": "外部隐蔽关联疑似串标",
        "clue_type": kind,
        "severity": sev,
        "detail": f"{detail}（属外部隐蔽关联线索，不作违法定性，需结合投标文件与保证金/IP/MAC进一步核查）",
    }


def _build_dry_run_forensics(subject_name: str, search_mode: bool) -> Dict[str, Any]:
    buyer = "示例城投数智运营有限公司" if search_mode else f"{subject_name}华东采购中心"
    w1 = subject_name if not search_mode else "示例甲科技有限公司"
    w2 = "示例乙系统集成有限公司"
    return {
        "dry_run": True,
        "summary_kpis": {
            "repeat_winner_pairs": 2,
            "max_consecutive_years": 3,
            "triangle_bindings": 1,
            "co_bidding_pairs": 2,
            "structural_anomalies": 2,
            "buyer_winner_links": 1,
            "collusion_clues": 2,
            "probed_entities": 3,
        },
        "repeat_winners": [
            {
                "buyer": buyer,
                "winner": w1,
                "win_count": 4,
                "buyer_win_share_pct": "66.7%",
                "years_span": "2023–2025（连中 3 年）",
                "consecutive_years": 3,
                "total_amount_wan": 1240.0,
                "total_amount_display": "1,240.00 万元",
                "agents": "示例招标代理有限公司(3次)",
                "tag": "【样例演练】连续多年单一甲方高频中标",
            },
            {
                "buyer": buyer,
                "winner": w2,
                "win_count": 2,
                "buyer_win_share_pct": "33.3%",
                "years_span": "2024–2025（连中 2 年）",
                "consecutive_years": 2,
                "total_amount_wan": 310.0,
                "total_amount_display": "310.00 万元",
                "agents": "示例招标代理有限公司(2次)",
                "tag": "【样例演练】连续复购绑定",
            },
        ],
        "agent_triangles": [
            {
                "buyer": buyer,
                "agent": "示例招标代理有限公司",
                "winner": w1,
                "co_count": 3,
                "note": "【样例演练】同一采购方+代理+中标人组合重复 3 次（仅作频次线索，需人工核查委派关系）",
            }
        ],
        "co_bidding_pairs": [
            {
                "entity_a": w1,
                "entity_b": w2,
                "co_projects": 2,
                "shared_buyers": buyer,
                "sample_titles": "【样例演练】智慧园区一期/二期机电集成项目",
                "note": "同标/同甲方高频同台出现",
            }
        ],
        "structural_anomalies": [
            {
                "anomaly_type": "近法定门槛金额",
                "severity": "提示",
                "project_title": "【样例演练】智能化改造工程（包二）",
                "detail": "中标金额 99.60 万元，紧贴 100 万元法定公开招标参考门槛",
                "publish_date": "2025-05-12",
            },
            {
                "anomaly_type": "超短投标窗口",
                "severity": "中关注",
                "project_title": "【样例演练】边缘网关紧急采购公告",
                "detail": "发布至截标间隔仅 3 天（2025-06-01 → 2025-06-04）",
                "publish_date": "2025-06-01",
            },
        ],
        "buyer_winner_links": [
            {
                "buyer": buyer,
                "winner": w2,
                "win_count": 2,
                "link_type": "多级股权共同股东/实控人",
                "severity": "高关注",
                "chain": f"{buyer} ←[L2: 55%]← 示例控股集团有限公司 →[L1: 80%]→ {w2}",
                "detail": "【样例演练】跨工商4级穿透发现招标方与中标方上溯至同一股东；属关联采购疑似线索，需人工核验是否履行关联交易回避",
            }
        ],
        "collusion_clues": [
            {
                "entity_a": w1,
                "entity_b": w2,
                "clue_type": "董监高交叉+突击零实缴核验（样例）",
                "severity": "高关注",
                "chain": f"{w1} ⇄[共用监事/同地址]⇄ {w2}",
                "detail": "【样例演练】两家同标中标候选人共用注册地址且一方实缴资本为 0 万元；疑似关联围标/陪标线索（不构成执法定性，须调取投标文件MAC/IP核验）",
            }
        ],
        "probed_profiles": [
            {
                "name": w2,
                "legal_rep": "示例代表人",
                "found_time": "2024-11-18",
                "oper_status": "存续",
                "paid_capital": "0.00 万元",
                "controllers": "示例控股集团有限公司",
                "risk_flags": "无",
            }
        ],
        "probe_errors": [],
        "methodology": "【样例演练】展示长期多次中标/铁三角/异常门槛检测与工商股权/串标关联核查数据结构。",
    }


def build_bidding_forensics(
    raw_items: Sequence[Mapping[str, Any]],
    *,
    subject_name: str,
    search_mode: bool = False,
    probe_result: Optional[Mapping[str, Any]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Run L3 domain-internal + L4 cross-entity bidding forensic analysis."""
    if dry_run:
        return _build_dry_run_forensics(subject_name, search_mode)

    probe_result = probe_result or {}
    profiles: Mapping[str, Mapping[str, Any]] = probe_result.get("profiles") or {}
    probe_errors: List[str] = list(probe_result.get("errors") or [])

    # 1. Normalize raw project observations
    bw_stats: Dict[Tuple[str, str], Dict[str, Any]] = {}
    buyer_totals: Dict[str, int] = {}
    tri_stats: Dict[Tuple[str, str, str], int] = {}
    co_pair_stats: Dict[Tuple[str, str], Dict[str, Any]] = {}
    buyer_winner_sets: Dict[str, set[str]] = {}
    anomalies: List[Dict[str, str]] = []
    buyer_subject_dates: Dict[Tuple[str, str], List[Tuple[dt.date, str]]] = {}
    project_contacts_by_org: Dict[str, set[str]] = {}

    for item in raw_items:
        title = _s(item.get("title") or item.get("biddingAnncTitle")) or "-"
        itype = _s(item.get("infoType") or item.get("biddingInfoType"))
        role = _s(item.get("role"))
        pub_str = _s(item.get("publishDate") or item.get("biddingPublishTime"))
        end_str = _s(item.get("endDate") or item.get("biddingEndTime"))
        pub_d = _parse_date(pub_str)
        end_d = _parse_date(end_str)
        amt_wan = _parse_amt_wan(item.get("biddingWinningVolume") or item.get("projectAmount") or item.get("biddingProjectAmount"))
        subjects = [str(s) for s in (item.get("subjectMatterList") or item.get("biddingSubjectMatter") or []) if s]

        buyers = _names_from_org_list(item.get("biddingPurchasingInfoList")) or _names_from_org_list(item.get("purchasingBidderList"))
        winners = _names_from_org_list(item.get("biddingWinningInfoList")) or _names_from_org_list(item.get("winningBidderList"))
        agents = _names_from_org_list(item.get("biddingAgentInfoList"))
        if not search_mode and not buyers and role == "招标" and subject_name and subject_name != "-":
            buyers = [subject_name]
        if not search_mode and not winners and role in ("中标", "候选") and subject_name and subject_name != "-":
            winners = [subject_name]
        cands = _extract_candidates_from_text(_s(item.get("contentExcerpt") or item.get("biddingContent")))
        all_bidders = list(dict.fromkeys([*winners, *cands]))

        # Capture announcement contact phone overlap across organizations
        for org_list in (item.get("biddingWinningInfoList"), item.get("winningBidderList"), item.get("biddingPurchasingInfoList"), item.get("purchasingBidderList")):
            if isinstance(org_list, list):
                for org in org_list:
                    if isinstance(org, Mapping):
                        oname = _s(org.get("name"))
                        if oname:
                            project_contacts_by_org.setdefault(oname, set()).update(_contacts_from_org_list([org]))

        # L3 Check A: Buyer × Winner repeat & consecutive year tracking
        is_win_notice = (
            ("采购意向" not in itype and "招标公告" not in itype)
            and (role in ("中标", "候选") or any(k in itype for k in ("中标", "成交", "结果", "候选", "合同", "单一来源")))
        )
        for b in (buyers or ["-"]):
            if b != "-":
                buyer_totals[b] = buyer_totals.get(b, 0) + 1
                buyer_winner_sets.setdefault(b, set()).update(w for w in all_bidders if w != b)
            for w in winners:
                if w == b or (not is_win_notice and not (item.get("biddingWinningInfoList") or item.get("winningBidderList"))):
                    continue
                if b == "-" and not is_win_notice:
                    continue
                key = (b, w)
                st = bw_stats.setdefault(key, {"wins": 0, "years": [], "amounts": [], "agents": {}, "titles": [], "dates": []})
                if is_win_notice or winners:
                    st["wins"] += 1
                if pub_d:
                    st["years"].append(pub_d.year)
                    st["dates"].append(pub_d)
                if amt_wan is not None:
                    st["amounts"].append(amt_wan)
                st["titles"].append(title)
                for ag in agents:
                    st["agents"][ag] = st["agents"].get(ag, 0) + 1
                    if b != "-":
                        tri_stats[(b, ag, w)] = tri_stats.get((b, ag, w), 0) + 1

        # L3 Check B: Same-announcement co-bidders (joint/multi-lot/candidate co-appearance)
        distinct_bidders = sorted(set(x for x in all_bidders if x and x != "-"))
        if len(distinct_bidders) >= 2:
            for a, b in itertools.combinations(distinct_bidders[:8], 2):
                pk = (a, b) if a < b else (b, a)
                cp = co_pair_stats.setdefault(pk, {"projects": 0, "buyers": set(), "titles": []})
                cp["projects"] += 1
                if buyers:
                    cp["buyers"].update(buyers)
                if len(cp["titles"]) < 4:
                    cp["titles"].append(title)

        # L3 Check C: Timing & amount anomalies
        if pub_d and end_d:
            gap = (end_d - pub_d).days
            if 0 <= gap < 5:
                anomalies.append({
                    "anomaly_type": "超短投标窗口",
                    "severity": "中关注",
                    "project_title": title,
                    "detail": f"公告发布到截标间隔仅 {gap} 天（{pub_str} → {end_str}），低于常规公开招标准备期",
                    "publish_date": pub_str or "-",
                })
        if amt_wan is not None:
            for thr in _THRESHOLDS_WAN:
                if thr * 0.94 <= amt_wan < thr:
                    anomalies.append({
                        "anomaly_type": "近法定门槛金额",
                        "severity": "提示",
                        "project_title": title,
                        "detail": f"公告金额 {amt_wan:,.2f} 万元，紧贴 {thr:.0f} 万元采购方式参考门槛",
                        "publish_date": pub_str or "-",
                    })
                    break
        if pub_d and buyers:
            subj_key = subjects[0][:12] if subjects else title[:10]
            for b in buyers:
                buyer_subject_dates.setdefault((b, subj_key), []).append((pub_d, title))

    # Rapid split-tendering signal (same buyer + similar subject within 30 days across >=2 notices)
    for (b, subj_k), entries in buyer_subject_dates.items():
        if len(entries) >= 2:
            entries.sort(key=lambda x: x[0])
            for i in range(1, len(entries)):
                if (entries[i][0] - entries[i - 1][0]).days <= 30:
                    anomalies.append({
                        "anomaly_type": "短期同标的连续采购",
                        "severity": "提示",
                        "project_title": entries[i][1],
                        "detail": f"采购方「{b}」于 30 天内围绕「{subj_k}」连续发布 {len(entries)} 笔公告，建议核查是否存在化整为零拆标",
                        "publish_date": entries[i][0].isoformat(),
                    })
                    break

    # Format Repeat Winners
    repeat_winners: List[Dict[str, Any]] = []
    max_streak_all = 0
    for (buyer, winner), st in sorted(bw_stats.items(), key=lambda x: (-x[1]["wins"], -(sum(x[1]["amounts"]) if x[1]["amounts"] else 0))):
        if st["wins"] <= 0:
            continue
        streak, span_str = _max_streak(st["years"])
        max_streak_all = max(max_streak_all, streak)
        tot_b = buyer_totals.get(buyer, 0)
        share = f"{st['wins'] / tot_b * 100:.1f}%" if buyer != "-" and tot_b > 0 else "-"
        tot_amt = sum(st["amounts"]) if st["amounts"] else None
        ag_txt = "、".join(f"{k}({v}次)" for k, v in sorted(st["agents"].items(), key=lambda kv: -kv[1])[:3]) or "-"
        tag = "跨年连续中标" if streak >= 2 else ("同采购方多次中标" if st["wins"] >= 2 else "单次中标样本")
        repeat_winners.append({
            "buyer": buyer,
            "winner": winner,
            "win_count": st["wins"],
            "buyer_win_share_pct": share,
            "years_span": span_str,
            "consecutive_years": streak,
            "total_amount_wan": round(tot_amt, 2) if tot_amt is not None else None,
            "total_amount_display": f"{tot_amt:,.2f} 万元" if tot_amt is not None else "-",
            "agents": ag_txt,
            "tag": tag,
        })

    # Format Agent Triangles
    agent_triangles = [
        {
            "buyer": b,
            "agent": ag,
            "winner": w,
            "co_count": cnt,
            "note": "同采购方-代理机构-中标人组合多次共现，建议核验代理遴选独立性" if cnt >= 2 else "已采集到采购方-代理-中标完整链条",
        }
        for (b, ag, w), cnt in sorted(tri_stats.items(), key=lambda x: -x[1])
        if cnt >= 2
    ]

    # Add co-bidding pairs inferred from same buyer repeated winners
    for b, wset in buyer_winner_sets.items():
        wlist = sorted(w for w in wset if w and w != "-")
        if 2 <= len(wlist) <= 8:
            for a, c in itertools.combinations(wlist, 2):
                pk = (a, c) if a < c else (c, a)
                if pk not in co_pair_stats:
                    co_pair_stats[pk] = {"projects": 0, "buyers": {b}, "titles": ["同采购方历史交集中标/入围"]}
                else:
                    co_pair_stats[pk]["buyers"].add(b)

    co_bidding_pairs = [
        {
            "entity_a": pk[0],
            "entity_b": pk[1],
            "co_projects": st["projects"],
            "shared_buyers": "、".join(sorted(x for x in st["buyers"] if x != "-")) or "-",
            "sample_titles": "；".join(st["titles"][:2]) or "-",
            "note": "同标共同中标/候选人" if st["projects"] >= 1 else "同采购方共现竞争主体",
        }
        for pk, st in sorted(co_pair_stats.items(), key=lambda x: (-x[1]["projects"], -len(x[1]["buyers"]), x[0]))
    ]

    # 2. L4 Forensics: Buyer ↔ Winner Equity & Executive Overlap
    buyer_winner_links: List[Dict[str, str]] = []
    seen_bw_links: set[Tuple[str, str, str]] = set()
    for rw in repeat_winners[:20]:
        b, w = rw["buyer"], rw["winner"]
        if b == "-" or w == "-" or b not in profiles or w not in profiles:
            continue
        for clue in _compare_pair(b, w, profiles[b], profiles[w]):
            sig = (b, w, clue["kind"] + ":" + clue["chain"])
            if sig in seen_bw_links:
                continue
            seen_bw_links.add(sig)
            buyer_winner_links.append({
                "buyer": b,
                "winner": w,
                "win_count": rw["win_count"],
                "link_type": clue["kind"],
                "severity": clue["severity"],
                "chain": clue["chain"],
                "detail": f"{clue['detail']}；需人工核验是否涉及关联方利益倾斜",
            })

    # 3. L4 Forensics: Bidder ↔ Bidder Collusion Clues (split Group-Internal vs External)
    collusion_clues: List[Dict[str, str]] = []
    group_affiliate_bids: List[Dict[str, str]] = []
    seen_col_links: set[Tuple[str, str, str]] = set()
    candidate_pairs: List[Tuple[str, str]] = [(p["entity_a"], p["entity_b"]) for p in co_bidding_pairs[:25]]
    probed_names = sorted({p["name"] for p in profiles.values() if p.get("probed")})
    for a, b in itertools.combinations(probed_names[:10], 2):
        pk = (a, b) if a < b else (b, a)
        if pk not in candidate_pairs:
            candidate_pairs.append(pk)

    buyer_set_all = {rw["buyer"] for rw in repeat_winners if rw["buyer"] != "-"}
    for a, b in candidate_pairs:
        if a in buyer_set_all and b in buyer_set_all:
            continue  # Pure buyer pairs are not bidder collusion pairs
        pa, pb = profiles.get(a), profiles.get(b)
        if pa and pb:
            for clue in _compare_pair(a, b, pa, pb):
                sig = (min(a, b), max(a, b), clue["kind"] + ":" + clue["chain"])
                if sig not in seen_col_links:
                    seen_col_links.add(sig)
                    classified = _classify_bidder_clue(a, b, pa, pb, clue)
                    rec = {
                        "entity_a": a,
                        "entity_b": b,
                        "category": classified["category"],
                        "clue_type": classified["clue_type"],
                        "severity": classified["severity"],
                        "chain": clue["chain"],
                        "detail": classified["detail"],
                    }
                    collusion_clues.append(rec)
                    if classified["category"] == "集团内关联单位同标":
                        group_affiliate_bids.append(rec)
            # Check synchronous founding date (< 30 days) or joint zero-paid shell
            fa, fb = _parse_date(pa.get("found_time")), _parse_date(pb.get("found_time"))
            if fa and fb and abs((fa - fb).days) <= 30:
                collusion_clues.append({
                    "entity_a": a,
                    "entity_b": b,
                    "clue_type": "双主体集中设立",
                    "severity": "中关注",
                    "chain": f"{a}({pa.get('found_time')}) ⇄[差 {abs((fa - fb).days)} 天]⇄ {b}({pb.get('found_time')})",
                    "detail": "两家主体成立日期高度接近，建议核验设立发起人背景",
                })
        # Also check raw notice contact overlap even without enterprise MCP match
        ca, cb = project_contacts_by_org.get(a, set()), project_contacts_by_org.get(b, set())
        if ca & cb:
            collusion_clues.append({
                "entity_a": a,
                "entity_b": b,
                "clue_type": "公告联系人电话重合",
                "severity": "高关注",
                "chain": f"{a} ⇄[公告同电话: {', '.join(sorted(ca & cb)[:2])}]⇄ {b}",
                "detail": "两家主体在招投标公告中登记了相同联系电话",
            })

    # Shell / Risk bidder check on probed winners
    probed_profiles_rows: List[Dict[str, Any]] = []
    seen_prof_names: set[str] = set()
    winner_set = {rw["winner"] for rw in repeat_winners}
    winner_wins_map: Dict[str, int] = {}
    for rw in repeat_winners:
        winner_wins_map[rw["winner"]] = winner_wins_map.get(rw["winner"], 0) + int(rw.get("win_count") or 0)
    for prof in profiles.values():
        pname = str(prof.get("name") or "")
        if not pname or pname in seen_prof_names or not prof.get("probed"):
            continue
        seen_prof_names.add(pname)
        paid_val = prof.get("paid_capital_val")
        paid_str = f"{paid_val:,.2f} 万元" if isinstance(paid_val, (int, float)) else "-"
        reg_val = prof.get("reg_capital_val")
        reg_str = f"{reg_val:,.2f} 万元" if isinstance(reg_val, (int, float)) else "-"
        lit_s = prof.get("litigation_stats") if isinstance(prof.get("litigation_stats"), Mapping) else {}
        enf_n = int(lit_s.get("enforcement_total") or 0)
        dis_n = int(lit_s.get("dishonest_total") or 0)
        lim_n = int(lit_s.get("limited_total") or 0)
        jd_n = int(lit_s.get("judgment_total") or 0)
        kt_n = int(lit_s.get("kaiting_total") or 0)
        cur_enf = int(lit_s.get("current_enforcement") or 0)
        hist_enf = int(lit_s.get("historical_enforcement") if lit_s.get("historical_enforcement") is not None else max(0, enf_n - cur_enf))
        cur_dis = int(lit_s.get("current_dishonest") or 0)
        hist_dis = int(lit_s.get("historical_dishonest") if lit_s.get("historical_dishonest") is not None else max(0, dis_n - cur_dis))
        cur_lim = int(lit_s.get("current_limited") or 0)
        hist_lim = int(lit_s.get("historical_limited") if lit_s.get("historical_limited") is not None else max(0, lim_n - cur_lim))
        cur_jd = int(lit_s.get("current_judgment") or 0)
        cur_kt = int(lit_s.get("current_kaiting") or 0)

        cur_flags_list = list(prof.get("current_risk_flags") or [])
        hist_flags_list = list(prof.get("historical_risk_flags") or [])
        if not cur_flags_list and not hist_flags_list and prof.get("risk_flags"):
            # Backward compatibility for synthetic/legacy mock profiles
            cur_flags_list = list(prof.get("risk_flags") or [])
        cur_flags_str = "、".join(cur_flags_list) or "无"
        hist_flags_str = "、".join(hist_flags_list) or "无"
        rflags = "、".join([*cur_flags_list, *hist_flags_list]) or "无显著风险标签"

        has_cur_high = bool(
            cur_dis > 0 or cur_lim > 0 or cur_enf >= 3
            or any("异常" in f or "非正常存续" in f for f in cur_flags_list)
        )
        has_cur_mid = bool(cur_enf > 0 or cur_flags_list)
        has_hist_severe = bool(hist_dis > 0 or hist_lim > 0)
        has_hist_any = bool(hist_enf > 0 or hist_flags_list)
        if has_cur_high:
            comp_grade = "高关注"
        elif has_cur_mid or has_hist_severe:
            comp_grade = "中关注"
        elif has_hist_any:
            comp_grade = "历史提示"
        else:
            comp_grade = "常规"

        probed_profiles_rows.append({
            "name": pname,
            "role_tag": "目标主体" if pname == subject_name else ("中标/候选主体" if pname in winner_set else "关联/采购主体"),
            "win_count": winner_wins_map.get(pname, 0),
            "legal_rep": str(prof.get("legal_rep") or "-"),
            "found_time": str(prof.get("found_time") or "-"),
            "oper_status": str(prof.get("oper_status") or "-"),
            "reg_capital": reg_str,
            "paid_capital": paid_str,
            "controllers": "、".join(prof.get("controllers") or []) or "-",
            "enforcement_total": enf_n,
            "dishonest_total": dis_n,
            "limited_total": lim_n,
            "judgment_total": jd_n,
            "kaiting_total": kt_n,
            "current_enforcement": cur_enf,
            "historical_enforcement": hist_enf,
            "current_dishonest": cur_dis,
            "historical_dishonest": hist_dis,
            "current_limited": cur_lim,
            "historical_limited": hist_lim,
            "current_judgment": cur_jd,
            "current_kaiting": cur_kt,
            "latest_enforcement_date": str(lit_s.get("latest_enforcement_date") or "-"),
            "latest_limited_date": str(lit_s.get("latest_limited_date") or "-"),
            "latest_dishonest_date": str(lit_s.get("latest_dishonest_date") or "-"),
            "latest_enforcement": str(lit_s.get("latest_enforcement") or "-"),
            "current_risk_flags": cur_flags_str,
            "historical_risk_flags": hist_flags_str,
            "compliance_grade": comp_grade,
            "risk_flags": rflags,
        })
        if pname in winner_set and cur_flags_list:
            sev_r = "高关注" if has_cur_high else "中关注"
            collusion_clues.append({
                "entity_a": pname,
                "entity_b": "当前/近期风控提示",
                "clue_type": "当前/近12月风控标签中标核验",
                "severity": sev_r,
                "chain": f"{pname} ─[当前/近12月风险]→ {cur_flags_str}",
                "detail": (
                    f"中标方存在当前或近12个月内公开风控记录（{cur_flags_str}；历史记录：{hist_flags_str}；近12月文书 {cur_jd} / 累计 {jd_n} 份），"
                    "建议立即核查投标资格审查表与信用中国实时状态"
                ),
            })
        elif pname in winner_set and hist_flags_list:
            sev_h = "中关注" if has_hist_severe else "提示"
            collusion_clues.append({
                "entity_a": pname,
                "entity_b": "历史风险复核（非当前）",
                "clue_type": "历史风险记录核验（近12月无新增）",
                "severity": sev_h,
                "chain": f"{pname} ─[12个月前历史记录]→ {hist_flags_str}",
                "detail": (
                    f"当前及近12个月内未检出新增被执行/失信/限高记录；仅存 12 个月以前的历史记录（{hist_flags_str}；累计文书 {jd_n} 份 / 开庭 {kt_n} 次），"
                    "大概率已结案或移出名单，仅作历史信用背景参考，正式准入前按需复核实时状态"
                ),
            })
        if pname in winner_set and isinstance(paid_val, (int, float)) and paid_val == 0 and (prof.get("zero_paid_holders") or 0) > 0:
            # Check if founded < 730 days (<=2 years; <=180d high alert) before any win
            fd = _parse_date(prof.get("found_time"))
            if fd:
                matched_gap = None
                matched_buyer = "-"
                for rw in repeat_winners:
                    if rw["winner"] == pname:
                        for d in bw_stats.get((rw["buyer"], pname), {}).get("dates", []):
                            gap = (d - fd).days
                            if 0 <= gap <= 730 and (matched_gap is None or gap < matched_gap):
                                matched_gap = gap
                                matched_buyer = rw["buyer"]
                if matched_gap is not None:
                    sev = "高关注" if matched_gap <= 180 else "中关注"
                    ctype = "突击成立且零实缴中标" if matched_gap <= 180 else "次新设零实缴主体中标"
                    collusion_clues.append({
                        "entity_a": pname,
                        "entity_b": matched_buyer,
                        "clue_type": ctype,
                        "severity": sev,
                        "chain": f"{pname}(成立 {prof.get('found_time')} / 实缴0) ─[{matched_gap}天后中标]→ {matched_buyer}",
                        "detail": f"中标主体成立仅 {matched_gap} 天且穿透显示股东实缴资本为 0 万元，建议核查实际履约人员与社保缴存情况",
                    })

    external_clues = [c for c in collusion_clues if c.get("category") != "集团内关联单位同标"]
    return {
        "dry_run": False,
        "summary_kpis": {
            "repeat_winner_pairs": sum(1 for r in repeat_winners if r["win_count"] >= 2),
            "single_win_samples": sum(1 for r in repeat_winners if r["win_count"] == 1),
            "max_consecutive_years": max_streak_all,
            "triangle_bindings": len(agent_triangles),
            "co_bidding_pairs": len(co_bidding_pairs),
            "structural_anomalies": len(anomalies),
            "buyer_winner_links": len(buyer_winner_links),
            "collusion_clues": len(collusion_clues),
            "external_collusion_clues": len(external_clues),
            "group_affiliate_bids": len(group_affiliate_bids),
            "probed_entities": len(probed_profiles_rows),
        },
        "repeat_winners": repeat_winners,
        "agent_triangles": agent_triangles,
        "co_bidding_pairs": co_bidding_pairs,
        "structural_anomalies": anomalies[:30],
        "buyer_winner_links": buyer_winner_links,
        "collusion_clues": collusion_clues,
        "group_affiliate_bids": group_affiliate_bids,
        "probed_profiles": probed_profiles_rows,
        "probe_errors": probe_errors,
        "methodology": (
            "融合标讯明细/正文候选人深度统计与跨企业工商 4 级股权/高管/同址同电/风险核查；"
            "严格区分「集团内关联单位同标（《招投标法实施条例》第34条核查）」与「外部隐蔽关联疑似串标」，"
            "均标注客观证据链与关注等级，用于辅助合规初筛与原件核验。"
        ),
    }
