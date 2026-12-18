#!/usr/bin/env python3
"""V2 Flagship Dual-Mode HTML Cockpit (Interactive Board + Publication-Grade A4 Print/PDF).

Supersedes BOTH the legacy V1 A4 report (`render_report.py`) and the old split radar
(`deliver_radar.py`). One cohesive HTML file delivers:
  - Screen Interactive Mode: Light/Dark themes, sticky quick-nav, executive summary cards,
    dual tender/win portraits with view switch, offline-SVG + interactive ECharts, AI
    opportunity purification funnel & P0/P1/P2 filters, visual L3+L4 forensic chains,
    clickable buyer clusters, multi-filter ledger + CSV export, and 9-term glossary.
  - Print / PDF A4 Mode (`@media print` + `cockpit_html_to_pdf`): crisp white institutional
    A4 layout, auto-expanded sub-panes, exact color preservation, zero sliced cards, and
    clean pagination — ready for direct browser print or automated PDF generation.
"""
from __future__ import annotations

import html
import json
import pathlib
import tempfile
from typing import Any, Dict, List, Mapping, Sequence

from bidding_profiles import render_dual_portrait_css, render_dual_portrait_html
from bidding_scenarios import get_scenario_meta, resolve_scenario_mode
from bidding_visuals import (
    highlight_conclusion_html,
    notice_type_badge_html,
    render_ai_opportunity_html,
    render_bidding_visuals_css,
    render_buyer_cluster_html,
    render_caliber_bento_html,
    render_data_issues_html,
    render_forensic_cards_html,
    render_glossary_html,
    render_section_header_html,
)
from opportunity_model import build_bidding_opportunity_model
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


def _render_forensic_network_svg(
    repeats: Sequence[Mapping[str, Any]],
    bw_links: Sequence[Mapping[str, Any]],
    collusions: Sequence[Mapping[str, Any]],
) -> str:
    """Build a crisp inline bipartite SVG network of repeat wins, equity links, and collusion ties."""
    buyers: List[str] = []
    winners: List[str] = []
    for r in repeats[:6]:
        b, w = str(r.get("buyer") or "").strip(), str(r.get("winner") or "").strip()
        if b and b != "-" and w and w != "-":
            if b not in buyers:
                buyers.append(b)
            if w not in winners:
                winners.append(w)
    for l in bw_links[:4]:
        b, w = str(l.get("buyer") or "").strip(), str(l.get("winner") or "").strip()
        if b and b != "-" and w and w != "-":
            if b not in buyers:
                buyers.append(b)
            if w not in winners:
                winners.append(w)
    for c in collusions[:4]:
        a, b_ent = str(c.get("entity_a") or "").strip(), str(c.get("entity_b") or "").strip()
        if a and a != "-" and a not in winners:
            winners.append(a)
        if b_ent and b_ent != "-" and b_ent not in ("合规准入提示", "-") and b_ent not in winners:
            winners.append(b_ent)
    buyers = buyers[:6]
    winners = winners[:8]
    if not buyers and not winners:
        return ""

    h = max(220, 48 + max(len(buyers), len(winners)) * 42)
    b_pos = {name: (155, 42 + i * ((h - 70) / max(1, len(buyers) - 1 if len(buyers) > 1 else 1))) for i, name in enumerate(buyers)}
    w_pos = {name: (615, 42 + i * ((h - 70) / max(1, len(winners) - 1 if len(winners) > 1 else 1))) for i, name in enumerate(winners)}
    parts = [
        f'<svg viewBox="0 0 880 {h}" width="100%" style="max-height:{h}px;background:var(--bg);border:1px solid var(--border);border-radius:8px;margin-bottom:12px;" xmlns="http://www.w3.org/2000/svg">',
        '<text x="20" y="20" font-size="11" font-weight="700" fill="#0f3a6e">招标主体（甲方）</text>',
        '<text x="615" y="20" font-size="11" font-weight="700" fill="#0f3a6e">中标 / 竞标主体（乙方）</text>',
        '<text x="260" y="20" font-size="10" fill="#64748b">蓝线=多次中标 · 红线=股权/人员关联 · 橙弧=同行竞标疑似关联</text>',
    ]
    repeat_edges, ownership_edges, bidder_links = set(), set(), set()
    for r in repeats[:8]:
        b, w = str(r.get("buyer") or ""), str(r.get("winner") or "")
        if b in b_pos and w in w_pos:
            x1, y1 = b_pos[b]
            x2, y2 = w_pos[w]
            repeat_edges.add((b, w))
            sw = min(4.5, 1.2 + float(r.get("win_count") or 1) * 0.5)
            parts.append(f'<line x1="{x1 + 110}" y1="{y1}" x2="{x2 - 8}" y2="{y2}" stroke="#0284c7" stroke-width="{sw:.1f}" opacity="0.55"/>')
    for l in bw_links[:6]:
        b, w = str(l.get("buyer") or ""), str(l.get("winner") or "")
        if b in b_pos and w in w_pos:
            x1, y1 = b_pos[b]
            x2, y2 = w_pos[w]
            ownership_edges.add((b, w))
            parts.append(f'<line x1="{x1 + 110}" y1="{y1}" x2="{x2 - 8}" y2="{y2}" stroke="#dc2626" stroke-width="2.4" stroke-dasharray="5,3"/>')
    for c in collusions[:6]:
        a, b_ent = str(c.get("entity_a") or ""), str(c.get("entity_b") or "")
        if a in w_pos and b_ent in w_pos and a != b_ent:
            x1, y1 = w_pos[a]
            x2, y2 = w_pos[b_ent]
            bidder_links.add(frozenset((a, b_ent)))
            parts.append(f'<path d="M {x1 + 220} {y1} Q 835 {(y1 + y2) / 2:.1f} {x2 + 220} {y2}" fill="none" stroke="#d97706" stroke-width="2" stroke-dasharray="4,2"/>')
    for name, (x, y) in b_pos.items():
        lbl = _esc(name[:16] + ("…" if len(name) > 16 else ""))
        parts.append(f'<rect x="16" y="{y - 13:.1f}" width="250" height="26" rx="6" fill="#e8f2fc" stroke="#0f3a6e" stroke-width="1"/>')
        parts.append(f'<text x="24" y="{y + 4:.1f}" font-size="11" fill="#0f3a6e">{lbl}</text>')
    for name, (x, y) in w_pos.items():
        lbl = _esc(name[:16] + ("…" if len(name) > 16 else ""))
        parts.append(f'<rect x="{x}" y="{y - 13:.1f}" width="230" height="26" rx="6" fill="#ffffff" stroke="#0284c7" stroke-width="1"/>')
        parts.append(f'<text x="{x + 8}" y="{y + 4:.1f}" font-size="11" fill="#0f172a">{lbl}</text>')
    parts.append("</svg>")
    from chart_evidence import describe_reading

    reading = f"图中左侧绘有 {len(b_pos)} 个招标主体，右侧绘有 {len(w_pos)} 个中标或竞标主体。"
    links = [
        f"蓝线表示多次中标，共 {len(repeat_edges)} 组",
        f"红线表示股权或人员关联，共 {len(ownership_edges)} 组",
        f"橙色弧线表示待核验的竞标关联线索，共 {len(bidder_links)} 组",
    ]
    present = [label for label, edges in zip(links, (repeat_edges, ownership_edges, bidder_links)) if edges]
    if present:
        reading += "。".join(present) + "。"
    return describe_reading("".join(parts), reading)


def _chart_block(title: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    return (
        '<div class="chart-card">'
        f'<div class="panel-title"><span>{_esc(title)}</span><span class="badge">ECharts</span></div>'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _chart_specs(model: Mapping[str, Any]) -> List[tuple[str, str, Dict[str, Any]]]:
    specs: List[tuple[str, str, Dict[str, Any]]] = []
    subj = model.get("subject_distribution") or []
    if subj:
        specs.append((
            "核心标的 / 项目类型分布",
            "bar",
            {
                "type": "bar",
                "orient": "h",
                "names": [str(x["name"])[:16] for x in subj[:8]][::-1],
                "values": [float(x["value"]) for x in subj[:8]][::-1],
            },
        ))
    reg = model.get("region_distribution") or []
    if reg:
        specs.append((
            "项目地区覆盖分布",
            "bar",
            {
                "type": "bar",
                "orient": "v",
                "names": [str(x["name"])[:10] for x in reg[:10]],
                "values": [float(x["value"]) for x in reg[:10]],
            },
        ))
    amt = model.get("amount_or_type_distribution") or []
    if amt:
        specs.append((
            "金额区间 / 公告类型构成",
            "pie",
            {
                "type": "pie",
                "donut": True,
                "data": [{"name": str(x["name"]), "value": float(x["value"])} for x in amt[:8]],
            },
        ))
    trend = model.get("trend_series") or []
    if trend:
        if "win_count" in trend[0] or "tender_count" in trend[0]:
            specs.append((
                "年度中标与招标节奏趋势",
                "line",
                {
                    "type": "line",
                    "area": True,
                    "x": [str(x["period"]) for x in trend],
                    "series": [
                        {"name": "中标", "data": [int(x.get("win_count", 0)) for x in trend]},
                        {"name": "招标", "data": [int(x.get("tender_count", 0)) for x in trend]},
                    ],
                },
            ))
        else:
            specs.append((
                "近期公告发布波次趋势",
                "line",
                {
                    "type": "line",
                    "area": True,
                    "x": [str(x["period"]) for x in trend],
                    "series": [
                        {"name": "公告数量", "data": [int(x.get("notice_count", 0)) for x in trend]},
                    ],
                },
            ))
    return specs


def _build_executive_summary_cards(
    payload: Mapping[str, Any],
    model: Mapping[str, Any],
    dual_profiles: Mapping[str, Any],
    forensics: Mapping[str, Any],
    *,
    opp_on: bool,
    deep_on: bool,
) -> List[Dict[str, str]]:
    """Build 3-4 crisp executive verdict cards for the top hero decision strip."""
    custom = payload.get("executive_highlights")
    if isinstance(custom, list) and custom:
        cards: List[Dict[str, str]] = []
        for c in custom[:4]:
            if isinstance(c, Mapping) and c.get("body"):
                cards.append({
                    "tone": str(c.get("tone") or "navy"),
                    "tag": str(c.get("tag") or "核心研判"),
                    "title": str(c.get("title") or "综合结论"),
                    "body": str(c.get("body")),
                })
        if cards:
            return cards

    cards = []
    # Card 1: Dual Portrait Positioning
    dual_type = str(dual_profiles.get("dual_role_type") or "").strip()
    dual_desc = str(dual_profiles.get("dual_role_summary") or "").strip()
    if dual_type or dual_desc:
        cards.append({
            "tone": "navy",
            "tag": "双视角角色定位",
            "title": dual_type or "招投标角色画像",
            "body": dual_desc or "已完成企业招标发包与中标交付双侧画像梳理。",
        })

    # Card 2: AI Opportunity Verdict OR Scale/Trend Summary when opp disabled
    ai_opp = model.get("ai_opportunity_analysis") or {}
    if opp_on and ai_opp.get("executive_judgment"):
        cards.append({
            "tone": "accent",
            "tag": "商机有效性核查结论",
            "title": str(ai_opp.get("analysis_mode") or "多维规则评估"),
            "body": str(ai_opp["executive_judgment"]),
        })
    else:
        w_prof = dual_profiles.get("win_profile") or {}
        t_prof = dual_profiles.get("tender_profile") or {}
        scale_txt = str(w_prof.get("summary") or t_prof.get("summary") or "")
        if scale_txt:
            cards.append({
                "tone": "accent",
                "tag": "核心业务规模与态势",
                "title": str(w_prof.get("role_positioning") or t_prof.get("role_positioning") or "标讯体量研判"),
                "body": scale_txt[:220] + ("…" if len(scale_txt) > 220 else ""),
            })

    # Card 3: Forensics / Compliance Key Finding
    f_kpis = forensics.get("summary_kpis") or {}
    group_affs = forensics.get("group_affiliate_bids") or []
    bw_links = forensics.get("buyer_winner_links") or []
    collusions = forensics.get("collusion_clues") or []
    repeats = [r for r in (forensics.get("repeat_winners") or []) if int(r.get("win_count") or 0) >= 2]
    if deep_on and group_affs:
        g0 = group_affs[0]
        cards.append({
            "tone": "warn",
            "tag": "合规核查（条例第34条）",
            "title": f"检出 {len(group_affs)} 组同集团关联单位同标",
            "body": (
                f"「{g0.get('entity_a', '-')}」与「{g0.get('entity_b', '-')}」存在同集团关联同标记录（{g0.get('clue_type', '集团关联')}）；"
                "建议对照《招标投标法实施条例》第34条核验双方是否参投同一标段或属合规联合体投标，避免与外部串标混淆。"
            ),
        })
    elif deep_on and (bw_links or collusions):
        top_c = bw_links[0] if bw_links else collusions[0]
        cards.append({
            "tone": "warn",
            "tag": "深度穿透合规线索",
            "title": f"发现招中标关联 {len(bw_links)} 条 / 竞标疑点 {len(collusions)} 条",
            "body": f"重点线索：{top_c.get('link_type') or top_c.get('clue_type', '-')} — {top_c.get('detail') or top_c.get('chain', '-')}；建议结合招投标原件与股权链路人工核实。",
        })
    elif repeats:
        r0 = repeats[0]
        cards.append({
            "tone": "ok",
            "tag": "高频合作黏性发现",
            "title": f"识别 {len(repeats)} 组多次中标配对（最长连中 {f_kpis.get('max_consecutive_years', 0)} 年）",
            "body": f"高频合作组合：「{r0.get('buyer', '-')}」←「{r0.get('winner', '-')}」中标 {r0.get('win_count', 0)} 次（{r0.get('years_span', '-')}，累计 {r0.get('total_amount_display', '-')}），反映存量合作关系稳固。",
        })
    else:
        hyg = model.get("data_hygiene") or {}
        if hyg.get("summary_text"):
            cards.append({
                "tone": "ok",
                "tag": "数据核查与清洁度",
                "title": "已完成多阶段归并与异常核查",
                "body": str(hyg["summary_text"]),
            })

    # Card 4: Concrete Commercial Action
    p_cards = ai_opp.get("priority_opportunities") or [] if opp_on else []
    if p_cards:
        top_p = p_cards[0]
        cards.append({
            "tone": "ok",
            "tag": f"优先跟进事项（{top_p.get('优先级', 'P0')}）",
            "title": str(top_p.get("机会主题") or "高优切入策略"),
            "body": str(top_p.get("AI 切入策略与建议") or "-"),
        })
    else:
        t_act = str((dual_profiles.get("tender_profile") or {}).get("action_takeaway") or "").strip()
        w_act = str((dual_profiles.get("win_profile") or {}).get("action_takeaway") or "").strip()
        act_body = " ".join(x for x in (t_act, w_act) if x)
        if act_body:
            cards.append({
                "tone": "ok",
                "tag": "双侧商务切入建议",
                "title": "围绕核心标的与主力区域精准切入",
                "body": act_body,
            })

    return cards[:4]


def render_cockpit_html(payload: Mapping[str, Any]) -> str:
    """Render standalone V2 Flagship Dual-Mode HTML (Interactive Cockpit + A4 Print/PDF)."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    model = core.get("bidding_opportunities") or build_bidding_opportunity_model(
        payload, dry_run=bool(ds.get("dry_run"))
    )
    kpis = model.get("kpis") or {}
    notices: List[Dict[str, Any]] = list(model.get("notice_records") or [])
    potentials: List[Dict[str, Any]] = list(model.get("potential_opportunities") or [])
    purchases: List[Dict[str, Any]] = list(model.get("purchase_leads") or [])
    buyers: List[Dict[str, Any]] = list(model.get("buyer_summary") or [])
    forensics: Mapping[str, Any] = model.get("forensics") or {}
    f_repeats: List[Dict[str, Any]] = list(forensics.get("repeat_winners") or [])
    f_bw_links: List[Dict[str, Any]] = list(forensics.get("buyer_winner_links") or [])
    f_collusions: List[Dict[str, Any]] = list(forensics.get("collusion_clues") or [])
    enabled: Mapping[str, Any] = model.get("enabled_modules") or {}
    pot_on = bool(enabled.get("potential_enabled", bool(potentials)))
    pur_on = bool(enabled.get("purchase_enabled", bool(purchases)))
    opp_on = pot_on or pur_on
    deep_on = bool(enabled.get("deep_probe_enabled", True))
    hygiene: Mapping[str, Any] = model.get("data_hygiene") or ds.get("data_hygiene") or {}
    caliber_formal: Mapping[str, Any] = model.get("caliber_formal") or {}
    dual_profiles: Mapping[str, Any] = model.get("dual_profiles") or core.get("bidding_profiles") or {}

    subject_name = str(model.get("subject_name") or (payload.get("subject") or {}).get("enterprise") or "招投标")
    generated_at = str(ds.get("generated_at") or "")[:10] or "-"
    ai_applied = bool(ds.get("ai_insights_applied"))
    types_opt = sorted({str(n.get("info_type") or "") for n in notices if n.get("info_type") not in (None, "", "-")})
    regions_opt = sorted({str(n.get("region_province") or "") for n in notices if n.get("region_province") not in (None, "", "未标注地区")})

    valid_potentials = [p for p in potentials if not p.get("is_distorted")]
    distorted_potentials = [p for p in potentials if p.get("is_distorted")]
    active_purchases = [r for r in purchases if not r.get("is_expired")]
    expired_purchases = [r for r in purchases if r.get("is_expired")]

    # Top Executive Decision Strip
    exec_cards = _build_executive_summary_cards(
        payload, model, dual_profiles, forensics, opp_on=opp_on, deep_on=deep_on
    )
    exec_strip_html = ""
    if exec_cards:
        ec_items = "".join(
            f'<article class="exec-card tone-{_esc(c["tone"])}">'
            f'<div class="exec-head"><span class="exec-tag">{_esc(c["tag"])}</span><strong class="exec-title">{_esc(c["title"])}</strong></div>'
            f'<div class="exec-body">{highlight_conclusion_html(c["body"])}</div>'
            '</article>'
            for c in exec_cards
        )
        exec_strip_html = (
            '<section class="exec-strip" id="sec-exec">'
            '<div class="exec-strip-head">'
            '<span class="exec-strip-pill">核心决策研判摘要</span>'
            f'<span class="exec-strip-meta">数据生成日期：{_esc(generated_at)} ｜ {"补充研判结论" if ai_applied else "多维规则评估汇总"}</span>'
            '</div>'
            f'<div class="exec-grid">{ec_items}</div>'
            '</section>'
        )

    sec_no = 0

    def _next_num() -> str:
        nonlocal sec_no
        sec_no += 1
        return f"{sec_no:02d}"

    # 01. 口径与边界 Bento Card
    caliber_inner = render_caliber_bento_html(
        caliber_formal,
        fallback_scope=str(model.get("methodology_note") or "-"),
        fallback_limit=str((payload.get("caliber") or {}).get("limit") or "-"),
    )
    caliber_card_html = (
        '<section class="sec-card" id="sec-caliber">'
        f'{render_section_header_html(_next_num(), "口径与边界", "明确本次分析的数据范围、公开参考依据以及阅读与使用边界。", "数据范围 · 参考依据 · 注意事项")}'
        f'{caliber_inner}'
        '</section>'
    )

    # 02. 数据问题发现以及处理方式
    issues_inner = render_data_issues_html(hygiene)
    data_issues_html = ""
    if issues_inner:
        sum_txt = str(hygiene.get("summary_text") or "")
        data_issues_html = (
            '<section class="sec-card" id="sec-issues">'
            f'{render_section_header_html(_next_num(), "数据问题发现以及处理方式", "公开招投标数据常含转载重复、多阶段拆分、失真周期与过期直采，本节透明披露检出问题及处置口径。", sum_txt[:66] + ("…" if len(sum_txt) > 66 else ""))}'
            f'{issues_inner}'
            '</section>'
        )

    # 03. 招标画像 & 中标画像
    portraits_html = ""
    dp_body = render_dual_portrait_html(dual_profiles, variant="radar")
    if dp_body:
        portraits_html = (
            '<section class="sec-card" id="sec-portraits">'
            f'{render_section_header_html(_next_num(), "企业招标与中标情况", "左侧从甲方采购发包视角识别需求与预算，右侧从乙方中标供应视角评估交付能力与主要客户，支持切换单侧精读。", "甲方发包 ⇄ 乙方中标")}'
            f'{dp_body}'
            '</section>'
        )

    # 04. ECharts Distribution & Trend Grid
    chart_blocks = [_chart_block(t, k, s) for t, k, s in _chart_specs(model)]
    if not chart_blocks:
        qr = ds.get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        chart_blocks.append(
            _chart_block(
                "标讯维度数据覆盖度",
                "gauge",
                {"type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 维）"},
            )
        )
    charts_html = (
        '<section class="sec-card" id="sec-charts">'
        f'{render_section_header_html(_next_num(), "核心标的、区域、金额与年度趋势分布", "可视化呈现核心品目、地域覆盖、金额结构与历史年度走势；图表支持离线矢量首屏与悬浮交互。", "统计分布可视化")}'
        '<div class="bv-note"><strong>口径注释：</strong>标的分布、区域分布、金额区间与年度趋势优先取自公开登记全量历史统计聚合；市场检索模式或统计项为空时则基于本次展示明细聚合，阅读时建议按“全量历史”与“近期样本”分层对照。</div>'
        f'<div class="charts-grid">{"".join(chart_blocks)}</div>'
        '</section>'
    )

    # 05. AI 潜在机会分析与商机池（关闭时彻底隐藏）
    opp_section_html = ""
    if opp_on:
        opp_inner = render_ai_opportunity_html(model, variant="radar")
        if pot_on and pur_on:
            opp_title = f"周期复购与潜在商机池（有效复购 {len(valid_potentials)} 条 / 在期直采 {len(active_purchases)} 条；拦截异常 {len(distorted_potentials) + len(expired_purchases)} 条）"
        elif pot_on:
            opp_title = f"周期复购与潜在商机池（有效 {len(valid_potentials)} 条；排除异常 {len(distorted_potentials)} 条）"
        else:
            opp_title = f"周期复购与潜在商机 · 企业直采需求（在期 {len(active_purchases)} 条；过期 {len(expired_purchases)} 条）"
        if opp_inner:
            opp_section_html = (
                '<section class="sec-card" id="sec-opps">'
                f'{render_section_header_html(_next_num(), opp_title, "先剔除同日重复、异常超短周期与过期直采干扰，再融合双侧画像与拟建审批输出 P0/P1/P2 分级跟进建议。", "商机有效性核查", badge_accent=True)}'
                f'{opp_inner}'
                '</section>'
            )

    # 06. 深度取证
    forensic_svg = _render_forensic_network_svg(
        f_repeats, f_bw_links if deep_on else [], f_collusions if deep_on else []
    )
    f_title = (
        "重复中标、股权关联（1–4 层）与疑似串标核查"
        if deep_on
        else "重复中标与中标时间分布核查"
    )
    f_sec_num = _next_num()
    forensic_inner = render_forensic_cards_html(forensics, deep_on=deep_on, network_svg=forensic_svg)
    probed_profs = [p for p in (forensics.get("probed_profiles") or []) if isinstance(p, Mapping)]
    probed_tbl_html = ""
    if deep_on and probed_profs:
        pr_rows = []
        for p in probed_profs:
            grade = str(p.get("compliance_grade") or "常规")
            g_cls = "bv-sev-high" if grade == "高关注" else ("bv-sev-mid" if grade == "中关注" else "bv-sev-low")
            cur_f = str(p.get("current_risk_flags") or "无")
            hist_f = str(p.get("historical_risk_flags") or "无")
            cur_html = (
                f"<span style='color:#dc2626;font-weight:700;'>{_esc(cur_f)}</span>"
                if cur_f not in ("", "-", "无")
                else "<span style='color:#059669;font-weight:600;'>无（近12月零新增）</span>"
            )
            hist_html = (
                f"<span style='color:#64748b;'>{_esc(hist_f)}</span>"
                if hist_f not in ("", "-", "无")
                else "<span style='color:var(--muted);'>无</span>"
            )
            lit_s = f"近12月文书 {p.get('current_judgment', 0)} / 累计 {p.get('judgment_total', 0)}；开庭 {p.get('kaiting_total', 0)}"
            pr_rows.append(
                f"<tr><td><strong>{_esc(p.get('name'))}</strong><div style='font-size:11px;color:var(--muted);'>{_esc(p.get('role_tag') or '穿透主体')} · 法代：{_esc(p.get('legal_rep'))}</div></td>"
                f"<td style='white-space:nowrap;'>{_esc(p.get('found_time'))}<div style='font-size:11px;color:var(--muted);'>{_esc(p.get('oper_status'))}</div></td>"
                f"<td>{_esc(p.get('controllers') or '-')}</td>"
                f"<td>{cur_html}</td>"
                f"<td>{hist_html}</td>"
                f"<td><span class='bv-sev {g_cls}'>{_esc(grade)}</span><div style='font-size:11px;color:var(--muted);margin-top:2px;'>{_esc(lit_s)}</div></td></tr>"
            )
        probed_tbl_html = (
            '<div style="margin-top:14px;">'
            f'<div style="font-size:13px;font-weight:700;color:var(--navy);margin-bottom:6px;">关联主体的工商登记、实控人与司法记录（共 {len(probed_profs)} 家 · 区分当前/近12月与历史）</div>'
            '<div style="font-size:11.5px;color:var(--muted);margin-bottom:8px;">口径说明：当前风险包含工商当前经营异常/非正常存续及近12个月内立案执行的记录；12个月以前记录单列为历史风险（可能已结案或移出名单），不混入当前风险。</div>'
            '<table><thead><tr><th>关联主体与角色</th><th>成立与状态</th><th>实际控制人</th><th>当前 / 近12个月风险</th><th>历史风险（12个月前）</th><th>合规评级与涉诉</th></tr></thead>'
            f'<tbody>{"".join(pr_rows)}</tbody></table></div>'
        )
    forensic_section_html = (
        '<section class="sec-card" id="sec-forensics">'
        f'{render_section_header_html(f_sec_num, f_title, "按公告核对采购方与中标企业的合作次数。股权、高管和司法记录单独列示，供进一步核查。", "公告与关联记录")}'
        f'{forensic_inner}{probed_tbl_html}'
        '</section>'
    )

    # 07. 活跃采购方聚类
    b_sec_num = _next_num()
    buyer_cluster_inner = render_buyer_cluster_html(buyers)
    buyers_section_html = (
        '<section class="sec-card" id="sec-buyers">'
        f'{render_section_header_html(b_sec_num, f"活跃采购方 / 业主聚类（{len(buyers)} 家）", "统计本次展示明细中实际出现的采购/业主单位频次与地区；点击任意采购方卡片即可联动筛选下方标讯台账。", "点击卡片联动台账")}'
        f'{buyer_cluster_inner}'
        '</section>'
    )

    # 08. 交互台账 + 09. 术语注释
    ledger_sec_num = _next_num()
    glossary_sec_num = _next_num()
    glossary_section_html = (
        '<section class="sec-card" id="sec-glossary">'
        f'{render_section_header_html(glossary_sec_num, "指标口径与专业术语注释", "对报告中涉及的集中度、统计基数、不完整年度、机会分级、可信度及取证术语做统一解释，便于业务与管理层快速准确解读。", "阅读说明与术语表")}'
        f'{render_glossary_html()}'
        '</section>'
    )

    # Sticky Quick-Nav
    nav_links = [("#sec-exec", "核心研判"), ("#sec-caliber", "口径与边界")]
    if data_issues_html:
        nav_links.append(("#sec-issues", "数据问题与处理"))
    if portraits_html:
        nav_links.append(("#sec-portraits", "招标/中标双画像"))
    nav_links.append(("#sec-charts", "分布与趋势"))
    if opp_section_html:
        nav_links.append(("#sec-opps", "周期复购与潜在商机"))
    nav_links.extend([
        ("#sec-forensics", "重复中标核查"),
        ("#sec-buyers", "活跃采购方"),
        ("#sec-ledger", "标讯台账"),
        ("#sec-glossary", "术语注释"),
    ])
    quicknav_html = (
        '<nav class="bv-quicknav" aria-label="板块快速导航"><div class="bv-quicknav-inner">'
        '<span style="font-size:11.5px;font-weight:700;color:var(--muted);">板块直达：</span>'
        + "".join(f'<a class="bv-qlink" href="{href}">{_esc(lbl)}</a>' for href, lbl in nav_links)
        + '</div></nav>'
    )

    sub_opp_part = f" | 有效复购：{len(valid_potentials)} 条" if pot_on else ""
    if pur_on:
        sub_opp_part += f" | 在期直采：{len(active_purchases)} 条"

    scen_mode = resolve_scenario_mode(payload)
    scen_meta = get_scenario_meta(scen_mode)
    board_title = scen_meta["html_prefix"]
    if scen_mode == "compliance":
        fk_c = forensics.get("summary_kpis") or {}
        cur_risk_cnt = sum(1 for p in probed_profs if str(p.get("current_risk_flags") or "无") not in ("", "-", "无"))
        hist_risk_cnt = sum(
            1 for p in probed_profs
            if str(p.get("current_risk_flags") or "无") in ("", "-", "无")
            and str(p.get("historical_risk_flags") or "无") not in ("", "-", "无")
        )
        opp_kpi_card_html = (
            f'<div class="kpi kpi-accent"><div class="label">穿透主体 / 当前风险 / 历史提示</div>'
            f'<div class="val">{fk_c.get("probed_entities", len(probed_profs))} 家 / {cur_risk_cnt} / {hist_risk_cnt}</div>'
            f'<div class="hint">近12月风险 {cur_risk_cnt} 家 · 仅12月前历史记录 {hist_risk_cnt} 家 · 招中标关联 {fk_c.get("buyer_winner_links", 0)} 条</div></div>'
        )
    elif pot_on and pur_on:
        opp_kpi_card_html = (
            f'<div class="kpi kpi-accent"><div class="label">有效复购 / 在期直采</div>'
            f'<div class="val">{len(valid_potentials)} / {len(active_purchases)} 条</div>'
            f'<div class="hint">已排除异常预测 {len(distorted_potentials)} 条 / 过期直采 {len(expired_purchases)} 条</div></div>'
        )
    elif pot_on:
        opp_kpi_card_html = (
            f'<div class="kpi kpi-accent"><div class="label">有效定期复购商机</div>'
            f'<div class="val">{len(valid_potentials)} 条</div>'
            f'<div class="hint">原始 {len(potentials)} 条，排除异常预测 {len(distorted_potentials)} 条</div></div>'
        )
    elif pur_on:
        opp_kpi_card_html = (
            f'<div class="kpi kpi-accent"><div class="label">在期企业直采线索</div>'
            f'<div class="val">{len(active_purchases)} 条</div>'
            f'<div class="hint">原始 {len(purchases)} 条，分离过期 {len(expired_purchases)} 条</div></div>'
        )
    else:
        opp_kpi_card_html = ""

    qf_chips = ['<button type="button" class="bv-qf-chip active" data-qf-type="">全部类型</button>']
    for tp in types_opt[:6]:
        qf_chips.append(f'<button type="button" class="bv-qf-chip" data-qf-type="{_esc(tp)}">{_esc(tp)}</button>')
    qf_chips_html = f'<div class="bv-qfilters" id="bvQuickFilters">{"".join(qf_chips)}</div>'

    init_rows_html = "".join(
        f"<tr><td>{n['index']}</td>"
        f"<td><strong>{_esc(n['title'])}</strong>"
        f"<div style='font-size:11px;color:var(--muted)'>标的：{_esc(n['subject_matter'])}"
        + (" · <span style='color:#d97706;font-weight:600;'>同项目多阶段</span>" if n.get("lifecycle_duplicate") else "")
        + (f" · <span style='color:#dc2626;font-weight:600;'>{_esc(n.get('amount_anomaly'))}</span>" if n.get("amount_anomaly") else "")
        + "</div></td>"
        f"<td>{notice_type_badge_html(n['info_type'])}</td>"
        f"<td>{_esc(n['role_or_project_type'])}</td><td>{_esc(n['region'])}</td>"
        f"<td style='text-align:right;font-variant-numeric:tabular-nums;font-weight:600;'>{_esc(n['amount_display'])}</td>"
        f"<td style='white-space:nowrap;'>{_esc(n['publish_date'])}</td>"
        f"<td>{_esc(n['buyer'])}</td></tr>"
        for n in notices[:60]
    ) or "<tr><td colspan='8'>当前条件下无公告记录</td></tr>"

    notices_json = json.dumps(notices, ensure_ascii=False).replace("<", "\\u003c").replace("</script", "<\\/script")
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""
    status_label = "样例演练" if ds.get("dry_run") else "真实数据"
    role_badge = str(dual_profiles.get("dual_role_type") or "")
    role_pill = f'<span class="hero-pill">{_esc(role_badge)}</span>' if role_badge else ""
    ai_pill = '<span class="hero-pill hero-pill-ai">补充研判结论</span>' if ai_applied else ""
    dual_portrait_css = render_dual_portrait_css(variant="radar")
    visuals_css = render_bidding_visuals_css(variant="radar")

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(subject_name)} · {_esc(board_title)}</title>
<style>
:root {{
  --bg:#f4f7fb; --card:#ffffff; --ink:#0f172a; --muted:#64748b;
  --navy:#0f3a6e; --accent:#0284c7; --border:#dbe5f0; --badge:#e8f2fc; --badge-fg:#0b4f94;
}}
body.theme-dark {{
  --bg:#09111f; --card:#101c30; --ink:#e2e8f0; --muted:#94a3b8;
  --navy:#1d4ed8; --accent:#38bdf8; --border:#1e304d; --badge:#172b4d; --badge-fg:#93c5fd;
}}
*{{box-sizing:border-box;}}
html{{scroll-behavior:smooth;}}
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;background:var(--bg);color:var(--ink);line-height:1.55;}}
.topbar{{background:linear-gradient(120deg,#082040,#0f4c81 62%,#0284c7);color:#fff;padding:20px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px;}}
.topbar-title-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}}
.topbar h1{{margin:0;font-size:21px;letter-spacing:.2px;}}
.hero-pill{{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.32);color:#fff;padding:2px 10px;border-radius:999px;font-size:11px;font-weight:700;}}
.hero-pill-ai{{background:rgba(34,197,94,.22);border-color:rgba(134,239,172,.5);color:#dcfce7;}}
.sub{{font-size:12px;opacity:.9;margin-top:5px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;transition:background .15s;}}
.btn:hover{{background:rgba(255,255,255,.24);}}
.btn-primary{{background:#ffffff;color:#0b2952;border-color:#ffffff;font-weight:700;}}
.btn-primary:hover{{background:#e0f2fe;}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 44px;display:flex;flex-direction:column;gap:16px;}}

/* Top Executive Decision Summary Strip */
.exec-strip{{background:var(--card);border:1px solid var(--border);border-top:4px solid var(--navy);border-radius:11px;padding:15px 18px;box-shadow:0 3px 12px rgba(15,23,42,.04);scroll-margin-top:54px;}}
.exec-strip-head{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:11px;}}
.exec-strip-pill{{background:var(--navy);color:#fff;padding:3px 12px;border-radius:999px;font-size:12px;font-weight:800;letter-spacing:.3px;}}
.exec-strip-meta{{font-size:11.5px;color:var(--muted);font-weight:600;}}
.exec-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px;}}
.exec-card{{background:var(--bg);border:1px solid var(--border);border-left:4px solid var(--navy);border-radius:9px;padding:11px 13px;display:flex;flex-direction:column;gap:6px;}}
.exec-card.tone-accent{{border-left-color:#0284c7;}}
.exec-card.tone-warn{{border-left-color:#d97706;}}
.exec-card.tone-ok{{border-left-color:#16a34a;}}
.exec-head{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}}
.exec-tag{{background:var(--badge);color:var(--badge-fg);padding:2px 8px;border-radius:4px;font-size:10.5px;font-weight:800;white-space:nowrap;}}
.exec-card.tone-warn .exec-tag{{background:#fef3c7;color:#92400e;}}
.exec-card.tone-ok .exec-tag{{background:#dcfce7;color:#166534;}}
body.theme-dark .exec-card.tone-warn .exec-tag{{background:#451a03;color:#fde68a;}}
body.theme-dark .exec-card.tone-ok .exec-tag{{background:#14532d;color:#bbf7d0;}}
.exec-title{{font-size:13px;color:var(--ink);}}
.exec-body{{font-size:12px;color:var(--ink);line-height:1.62;}}

.sec-card,.table-card{{background:var(--card);border:1px solid var(--border);border-radius:11px;padding:16px 18px;box-shadow:0 2px 8px rgba(15,23,42,.03);scroll-margin-top:54px;}}
{dual_portrait_css}
{visuals_css}
.trap-details{{margin-top:12px;border:1px solid var(--border);border-radius:8px;padding:9px 12px;background:var(--bg);}}
.trap-details summary{{cursor:pointer;font-size:12px;font-weight:700;color:var(--muted);padding:3px 0;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:13px 16px;box-shadow:0 2px 6px rgba(15,23,42,.03);}}
.kpi.kpi-accent{{border-top-color:#0284c7;}}
.kpi .label{{font-size:12px;color:var(--muted);font-weight:600;}}
.kpi .val{{font-size:22px;font-weight:800;color:var(--accent);margin:4px 0;font-variant-numeric:tabular-nums;}}
.kpi .hint{{font-size:11px;color:var(--muted);}}
.filter-bar{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 14px;display:flex;flex-wrap:wrap;gap:10px;align-items:end;}}
.fgroup{{display:flex;flex-direction:column;gap:4px;min-width:150px;}}
.fgroup label{{font-size:11px;color:var(--muted);font-weight:600;}}
.fgroup select,.fgroup input{{padding:7px 10px;border:1px solid var(--border);border-radius:6px;background:var(--bg);color:var(--ink);font-size:12px;}}
.fcheck{{display:flex;align-items:center;gap:6px;font-size:12px;padding-bottom:6px;}}
.charts-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:14px;scroll-margin-top:54px;}}
.chart-card{{background:var(--card);border:1px solid var(--border);border-radius:11px;padding:15px 16px;box-shadow:0 2px 8px rgba(15,23,42,.03);}}
.panel-title{{font-size:14.5px;font-weight:800;margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;}}
.table-card{{overflow-x:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:9px 10px;white-space:nowrap;}}
td{{padding:9px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
tr:hover td{{background:rgba(2,132,199,.06);}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.badge-accent{{background:#fef3c7;color:#92400e;}}
.empty-tip{{font-size:12px;color:var(--muted);padding:8px 0;}}
.print-footer{{display:none;}}

@media (max-width:860px){{.exec-grid{{grid-template-columns:1fr;}}}}

/* --- Publication-Grade Native A4 Print / PDF Mode --- */
@page {{ size: A4; margin: 11mm 10mm; }}
@media print {{
  * {{ -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
  :root, body.theme-dark {{
    --bg:#f8fafc !important; --card:#ffffff !important; --ink:#0f172a !important;
    --muted:#475569 !important; --navy:#0b2952 !important; --accent:#0284c7 !important;
    --border:#cbd9ea !important; --badge:#e8f2fc !important; --badge-fg:#0b4f94 !important;
  }}
  body {{ background:#ffffff !important; color:#0f172a !important; font-size:11px; line-height:1.5; }}
  .topbar {{ padding:14px 18px !important; border-radius:6px; margin-bottom:10px; }}
  .topbar h1 {{ font-size:17px !important; }}
  .actions,.bv-quicknav,.filter-bar,.bv-subtabs,.dp-tabs,.bv-qfilters,.chart-status {{ display:none !important; }}
  .wrap {{ max-width:none !important; padding:0 !important; gap:10px !important; }}
  .sec-card,.exec-strip,.table-card {{ box-shadow:none !important; padding:12px 14px !important; border-radius:6px !important; }}
  .bv-sec-head {{ break-after:avoid !important; page-break-after:avoid !important; }}
  .exec-card,.kpi,.dp-card,.bv-issue-card,.bv-play-card,.bv-cycle-card,.bv-trap-card,.chart-card,.bv-gloss-item,.bv-cal-box,.bv-ai-hero,.bv-buyer-card,tr {{
    break-inside:avoid !important; page-break-inside:avoid !important;
  }}
  .exec-grid {{ grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:8px !important; }}
  .kpi-grid {{ grid-template-columns:repeat(4,minmax(0,1fr)) !important; gap:8px !important; }}
  .kpi {{ padding:9px 11px !important; }}
  .kpi .val {{ font-size:16px !important; }}
  .bv-cal-top {{ grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:8px !important; }}
  .charts-grid {{ grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:10px !important; }}
  /* Auto-expand all tabbed panes & cards so print/PDF loses ZERO information */
  .bv-opp-pane.bv-hidden,.bv-for-pane.bv-hidden {{ display:block !important; }}
  .bv-play-card.bv-hidden {{ display:flex !important; }}
  #dpPortraitGrid.mode-tender .dp-card-w,#dpPortraitGrid.mode-win .dp-card-t {{ display:flex !important; }}
  #dpPortraitGrid.mode-tender,#dpPortraitGrid.mode-win {{ grid-template-columns:repeat(2,minmax(0,1fr)) !important; }}
  .print-footer {{ display:block !important; text-align:center; font-size:10px; color:#64748b; margin-top:12px; padding-top:8px; border-top:1px solid #cbd9ea; }}
}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <div class="topbar-title-row">
      <h1>{_esc(subject_name)} · {_esc(board_title)}</h1>
      {role_pill}{ai_pill}
    </div>
    <div class="sub">运行模式：{_esc(model.get('mode'))} | 公告与拟建明细：{kpis.get('notice_count', 0)} 条{sub_opp_part} | 数据形态：{_esc(status_label)} | 生成日期：{_esc(generated_at)}</div>
  </div>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换显示主题</button>
    <button class="btn" id="btnReset" type="button">重置筛选</button>
    <button class="btn" id="btnCsv" type="button">导出筛选 CSV</button>
    <button class="btn btn-primary" onclick="window.print()" type="button">打印 / 导出 PDF</button>
  </div>
</header>
{quicknav_html}
<main class="wrap">
  {exec_strip_html}
  <section class="kpi-grid">
    <div class="kpi"><div class="label">当前命中明细</div><div class="val" id="kpiCount">{kpis.get('notice_count', 0)} 条</div><div class="hint">含公开公告与拟建项目</div></div>
    <div class="kpi kpi-accent"><div class="label">筛选含金额合计</div><div class="val" id="kpiAmount">{_esc(kpis.get('visible_amount_display', '-'))}</div><div class="hint">累计明确披露有效金额项目</div></div>
    {opp_kpi_card_html}
    <div class="kpi"><div class="label">去重采购方 / 覆盖省区</div><div class="val" id="kpiBuyers">{kpis.get('buyer_count', 0)} 家 / {kpis.get('region_count', 0)} 类</div><div class="hint">基于本次样本统计</div></div>
  </section>
  {caliber_card_html}
  {data_issues_html}
  {portraits_html}
  {charts_html}
  {opp_section_html}
  {forensic_section_html}
  {buyers_section_html}
  <section class="sec-card table-card" id="sec-ledger">
    {render_section_header_html(ledger_sec_num, "标讯公告与拟建项目交互台账", "按公告类型、省区、最低金额或关键词筛选后，可导出所选记录；“-”表示原文未披露金额或采购方，标注“同项目多阶段”表示该记录与同项目其他公告已归组防重复计数。", "支持多维检索与 CSV 导出", title_suffix_html=f"（<span id='tblCount'>{len(notices)}</span> 条）")}
    {qf_chips_html}
    <div class="filter-bar" style="margin-bottom:12px;">
      <div class="fgroup"><label>公告类型</label><select id="fType"><option value="">全部类型</option>{"".join(f"<option value='{_esc(x)}'>{_esc(x)}</option>" for x in types_opt)}</select></div>
      <div class="fgroup"><label>项目省份/区域</label><select id="fRegion"><option value="">全部地区</option>{"".join(f"<option value='{_esc(x)}'>{_esc(x)}</option>" for x in regions_opt)}</select></div>
      <div class="fgroup"><label>最低项目金额(万元)</label><input id="fMinAmt" type="number" min="0" step="10" placeholder="如 100"></div>
      <div class="fgroup" style="flex:1;min-width:200px;"><label>标题/标的/采购方关键词</label><input id="fKw" type="text" placeholder="搜索项目标题、设备或业主单位..."></div>
      <label class="fcheck"><input id="fOnlyAmt" type="checkbox"> 仅看含金额项目</label>
    </div>
    <table>
      <thead><tr><th>#</th><th>公告/项目标题</th><th>公告类型</th><th>角色/类型</th><th>地区</th><th style="text-align:right;">项目金额</th><th>发布时间</th><th>采购单位</th></tr></thead>
      <tbody id="tblBody">{init_rows_html}</tbody>
    </table>
  </section>
  {glossary_section_html}
  <footer class="print-footer">{_esc(subject_name)} · {_esc(board_title)} · 生成时间 {_esc(generated_at)}</footer>
</main>
<script>
const ALL_NOTICES = {notices_json};
(function(){{
  const elType=document.getElementById('fType'), elReg=document.getElementById('fRegion'),
        elMin=document.getElementById('fMinAmt'), elKw=document.getElementById('fKw'),
        elAmt=document.getElementById('fOnlyAmt'), tbody=document.getElementById('tblBody');
  let filtered = ALL_NOTICES.slice();
  function esc(s){{return String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));}}
  function typeCls(t){{
    const s=String(t||'');
    if(s.includes('中标')||s.includes('成交')) return 'bv-t-win';
    if(s.includes('候选')) return 'bv-t-cand';
    if(s.includes('拟建')) return 'bv-t-plan';
    if(/更正|变更|答疑|流标|废标/.test(s)) return 'bv-t-warn';
    return 'bv-t-tender';
  }}
  function syncQuickChips(){{
    document.querySelectorAll('#bvQuickFilters .bv-qf-chip').forEach(ch=>{{
      ch.classList.toggle('active', (ch.getAttribute('data-qf-type')||'')===elType.value);
    }});
  }}
  function render(){{
    const tp=elType.value, rg=elReg.value, minA=parseFloat(elMin.value||'0')||0,
          kw=elKw.value.trim().toLowerCase(), onlyAmt=elAmt.checked;
    syncQuickChips();
    filtered = ALL_NOTICES.filter(n=>{{
      if(tp && n.info_type!==tp) return false;
      if(rg && n.region_province!==rg) return false;
      if(onlyAmt && (n.amount_wan===null || n.amount_wan===undefined)) return false;
      if(minA>0 && (n.amount_wan===null || n.amount_wan<minA)) return false;
      if(kw && !((n.title+' '+n.subject_matter+' '+n.buyer+' '+n.winner).toLowerCase().includes(kw))) return false;
      return true;
    }});
    document.getElementById('kpiCount').textContent=filtered.length+' 条';
    document.getElementById('tblCount').textContent=filtered.length;
    const withAmt=filtered.filter(n=>typeof n.amount_wan==='number' && !isNaN(n.amount_wan));
    if(withAmt.length){{
      const sumW=withAmt.reduce((a,b)=>a+b.amount_wan,0);
      document.getElementById('kpiAmount').textContent=sumW.toLocaleString(undefined,{{minimumFractionDigits:2,maximumFractionDigits:2}})+' 万元';
    }}else{{
      document.getElementById('kpiAmount').textContent='样本未披露金额';
    }}
    tbody.innerHTML = filtered.length ? filtered.slice(0,200).map(n=>`<tr><td>${{n.index}}</td><td><strong>${{esc(n.title)}}</strong><div style="font-size:11px;color:var(--muted)">标的：${{esc(n.subject_matter)}}${{n.lifecycle_duplicate?' · <span style="color:#d97706;font-weight:600;">同项目多阶段</span>':''}}${{n.amount_anomaly?' · <span style="color:#dc2626;font-weight:600;">'+esc(n.amount_anomaly)+'</span>':''}}</div></td><td><span class="badge ${{typeCls(n.info_type)}}">${{esc(n.info_type)}}</span></td><td>${{esc(n.role_or_project_type)}}</td><td>${{esc(n.region)}}</td><td style="text-align:right;font-variant-numeric:tabular-nums;font-weight:600;">${{esc(n.amount_display)}}</td><td style="white-space:nowrap;">${{esc(n.publish_date)}}</td><td>${{esc(n.buyer)}}</td></tr>`).join('') : "<tr><td colspan='8'>无匹配筛选条件的标讯记录</td></tr>";
  }}
  [elType,elReg,elMin,elKw,elAmt].forEach(el=>el.addEventListener('input',render));
  elAmt.addEventListener('change',render);
  document.querySelectorAll('#bvQuickFilters .bv-qf-chip').forEach(ch=>{{
    ch.addEventListener('click',()=>{{elType.value=ch.getAttribute('data-qf-type')||'';render();}});
  }});
  document.querySelectorAll('.bv-buyer-card').forEach(btn=>{{
    btn.addEventListener('click',()=>{{
      elKw.value=btn.getAttribute('data-buyer-filter')||'';
      render();
      const led=document.getElementById('sec-ledger');
      if(led) led.scrollIntoView({{behavior:'smooth',block:'start'}});
    }});
  }});
  document.getElementById('btnReset').onclick=()=>{{elType.value='';elReg.value='';elMin.value='';elKw.value='';elAmt.checked=false;render();}};
  document.getElementById('btnTheme').onclick=()=>document.body.classList.toggle('theme-dark');

  const dpGrid=document.getElementById('dpPortraitGrid');
  if(dpGrid){{
    document.querySelectorAll('.dp-tab').forEach(btn=>{{
      btn.addEventListener('click',()=>{{
        document.querySelectorAll('.dp-tab').forEach(b=>b.classList.remove('active'));
        btn.classList.add('active');
        const m=btn.getAttribute('data-dp-mode')||'both';
        dpGrid.classList.remove('mode-tender','mode-win');
        if(m==='tender') dpGrid.classList.add('mode-tender');
        else if(m==='win') dpGrid.classList.add('mode-win');
      }});
    }});
  }}

  document.querySelectorAll('#bvOppTabs .bv-tab-btn').forEach(btn=>{{
    btn.addEventListener('click',()=>{{
      document.querySelectorAll('#bvOppTabs .bv-tab-btn').forEach(b=>b.classList.remove('active'));
      btn.classList.add('active');
      const target=btn.getAttribute('data-opp-tab')||'all';
      document.querySelectorAll('.bv-opp-pane').forEach(pane=>{{
        const key=pane.getAttribute('data-opp-pane');
        pane.classList.toggle('bv-hidden', target!=='all' && key!==target);
      }});
    }});
  }});
  document.querySelectorAll('#bvPrioFilters .bv-prio-btn').forEach(btn=>{{
    btn.addEventListener('click',()=>{{
      document.querySelectorAll('#bvPrioFilters .bv-prio-btn').forEach(b=>b.classList.remove('active'));
      btn.classList.add('active');
      const p=btn.getAttribute('data-prio-filter')||'ALL';
      document.querySelectorAll('#bvPlayGrid .bv-play-card').forEach(card=>{{
        card.classList.toggle('bv-hidden', p!=='ALL' && card.getAttribute('data-prio')!==p);
      }});
    }});
  }});

  document.querySelectorAll('#bvForTabs .bv-tab-btn').forEach(btn=>{{
    btn.addEventListener('click',()=>{{
      document.querySelectorAll('#bvForTabs .bv-tab-btn').forEach(b=>b.classList.remove('active'));
      btn.classList.add('active');
      const target=btn.getAttribute('data-for-tab')||'all';
      document.querySelectorAll('.bv-for-pane').forEach(pane=>{{
        const key=pane.getAttribute('data-for-pane');
        pane.classList.toggle('bv-hidden', target!=='all' && key!==target);
      }});
    }});
  }});

  document.getElementById('btnCsv').onclick=()=>{{
    const head=['序号','类别','公告标题','公告类型','角色/项目类型','项目地区','金额(万元)','原始金额','发布时间','采购单位','中标单位','标的物','跟进状态'];
    const lines=[head.join(',')].concat(filtered.map(n=>[n.index,n.record_kind,n.title,n.info_type,n.role_or_project_type,n.region,n.amount_wan??'',n.amount_display,n.publish_date,n.buyer,n.winner,n.subject_matter,n.follow_status].map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')));
    const blob=new Blob(['\\uFEFF'+lines.join('\\n')],{{type:'text/csv;charset=utf-8;'}});
    const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='标讯商机筛选明细.csv'; a.click();
  }};
}})();
</script>
<script>{vendor_js}</script>
<script>
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function') return;
  document.querySelectorAll('.chart-frame').forEach(function(frame){{
    var el=frame.querySelector('.chart-canvas');
    if(!el) return;
    try{{
      var spec=JSON.parse(el.getAttribute('data-spec')||'{{}}');
      var opt=handaasChartOption(spec);
      if(!opt) return;
      var chart=echarts.init(el,null,{{renderer:'svg'}});
      chart.setOption(opt);
      frame.setAttribute('data-chart-state','interactive');
      var st=frame.querySelector('.chart-status');
      if(st) st.textContent='交互视图已就绪';
    }}catch(e){{}}
  }});
}})();
</script>
</body>
</html>"""
    return embed_static_charts(html_doc, vendor_path)


def cockpit_html_to_pdf(html_str: str, pdf_path: pathlib.Path) -> pathlib.Path:
    """Export the Flagship HTML directly to a crisp A4 PDF via headless Chrome/Chromium."""
    pdf_path = pathlib.Path(pdf_path).expanduser().resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".html", encoding="utf-8", delete=False) as tf:
        tf.write(html_str)
        tmp_path = pathlib.Path(tf.name)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = None
            for _lkw in ({"headless": True}, {"channel": "chrome", "headless": True}, {"channel": "msedge", "headless": True}):
                try:
                    browser = p.chromium.launch(**_lkw)
                    break
                except Exception:
                    continue
            if browser is None:
                browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1240, "height": 900})
            page.goto(f"file://{tmp_path.resolve()}", wait_until="load")
            page.wait_for_timeout(500)
            page.evaluate("document.querySelectorAll('details.v2-appendix-details').forEach(function(d){ d.open = true; })")
            page.pdf(
                path=str(pdf_path),
                format="A4",
                print_background=True,
                margin={"top": "10mm", "bottom": "10mm", "left": "9mm", "right": "9mm"},
            )
            browser.close()
    finally:
        tmp_path.unlink(missing_ok=True)
    return pdf_path
