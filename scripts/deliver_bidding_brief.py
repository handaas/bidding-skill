#!/usr/bin/env python3
"""Short IM/WeCom/Feishu-ready Markdown brief generator for bidding-skill."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping

from bidding_profiles import render_dual_portrait_markdown
from bidding_scenarios import get_scenario_meta, resolve_scenario_mode
from bidding_visuals import BIDDING_GLOSSARY, highlight_conclusion_markdown
from opportunity_model import build_bidding_opportunity_model

_CN_NUMS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]


def render_brief_markdown(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    model = core.get("bidding_opportunities") or build_bidding_opportunity_model(
        payload, dry_run=bool((payload.get("data_source") or {}).get("dry_run"))
    )
    kpis = model.get("kpis") or {}
    potentials: List[Dict[str, Any]] = list(model.get("potential_opportunities") or [])
    purchases: List[Dict[str, Any]] = list(model.get("purchase_leads") or [])
    notices: List[Dict[str, Any]] = list(model.get("notice_records") or [])
    buyers: List[Dict[str, Any]] = list(model.get("buyer_summary") or [])
    enabled: Mapping[str, Any] = model.get("enabled_modules") or {}
    pot_on = bool(enabled.get("potential_enabled", bool(potentials)))
    pur_on = bool(enabled.get("purchase_enabled", bool(purchases)))
    opp_on = pot_on or pur_on
    deep_on = bool(enabled.get("deep_probe_enabled", True))
    hygiene: Mapping[str, Any] = model.get("data_hygiene") or (payload.get("data_source") or {}).get("data_hygiene") or {}
    derived_kws: List[str] = list(model.get("derived_product_keywords") or [])
    caliber_formal: Mapping[str, Any] = model.get("caliber_formal") or {}
    dual_profiles: Mapping[str, Any] = model.get("dual_profiles") or core.get("bidding_profiles") or {}
    ai_opp: Mapping[str, Any] = model.get("ai_opportunity_analysis") or {}

    valid_potentials = [p for p in potentials if not p.get("is_distorted")]
    distorted_potentials = [p for p in potentials if p.get("is_distorted")]
    active_purchases = [r for r in purchases if not r.get("is_expired")]
    expired_purchases = [r for r in purchases if r.get("is_expired")]

    sec_idx = 0

    def _sec(title: str) -> str:
        nonlocal sec_idx
        num = _CN_NUMS[sec_idx] if sec_idx < len(_CN_NUMS) else str(sec_idx + 1)
        sec_idx += 1
        return f"## {num}、{title}"

    scen_mode = resolve_scenario_mode(payload)
    brief_prefix = get_scenario_meta(scen_mode)["brief_prefix"]
    lines: List[str] = [
        f"# {brief_prefix} · {model.get('subject_name', '-')}",
        "",
        _sec("口径与边界"),
        "",
        f"- **数据范围**：{caliber_formal.get('data_scope') or model.get('methodology_note', '-')}",
        f"- **参考依据**：{caliber_formal.get('reference_basis') or '公开招投标与采购公示平台数据。'}",
        f"- **需要注意的点**：{caliber_formal.get('attention_text') or (payload.get('caliber') or {}).get('limit', '-')}",
        "",
        _sec("核心概览"),
        "",
        f"- **命中公告与拟建明细**：{kpis.get('notice_count', 0)} 条（拟建项目 {kpis.get('planned_count', 0)} 条）",
    ]
    if pot_on and pur_on:
        lines.append(
            f"- **定期复购商机**：有效 `{len(valid_potentials)}` 条（排除异常 `{len(distorted_potentials)}` 条）｜"
            f"**企业直采线索**：在期 `{len(active_purchases)}` 条（过期参考 `{len(expired_purchases)}` 条）"
        )
    elif pot_on:
        lines.append(f"- **定期复购商机**：有效 `{len(valid_potentials)}` 条（排除异常 `{len(distorted_potentials)}` 条）")
    elif pur_on:
        lines.append(f"- **企业直采线索**：在期 `{len(active_purchases)}` 条（过期参考 `{len(expired_purchases)}` 条）")
    lines.extend([
        f"- **展示含金额合计**：{kpis.get('visible_amount_display', '-')}（含金额项目 {kpis.get('amount_disclosed_count', 0)} 条）",
        f"- **活跃采购方数**：{kpis.get('buyer_count', 0)} 家｜**涉及区域类目**：{kpis.get('region_count', 0)} 类",
        "",
    ])

    # 招标画像与中标画像
    dp_md = render_dual_portrait_markdown(dual_profiles)
    if dp_md:
        lines.append(_sec("招标画像与中标画像"))
        lines.append("")
        lines.append(dp_md)
        lines.append("")

    # AI 潜在机会综合研判（仅当开启商机模块）
    if opp_on and (ai_opp or potentials or purchases):
        lines.append(_sec("复购周期与采购线索（已核查）"))
        lines.append("")
        if ai_opp.get("executive_judgment"):
            lines.append(f"> {highlight_conclusion_markdown(ai_opp['executive_judgment'])}")
            lines.append("")
        for warn in (ai_opp.get("data_distortion_warnings") or [])[:3]:
            lines.append(f"- **异常记录说明**：{highlight_conclusion_markdown(warn)}")
        for card in (ai_opp.get("priority_opportunities") or [])[:5]:
            lines.append(
                f"- **[{card.get('优先级', '-')}] {card.get('机会主题', '-')}**（{card.get('可信度', '-')}）｜"
                f"对象：{card.get('目标对象', '-')}｜建议：{highlight_conclusion_markdown(card.get('AI 切入策略与建议', '-'))}"
            )
        if pot_on and valid_potentials:
            lines.append("")
            lines.append("### 有复购记录的采购方 Top 5")
            for p in valid_potentials[:5]:
                lines.append(
                    f"- **{p['enterprise']}**｜{p['subject_matter']}｜周期 `{p['cycle_label']}`｜推算下次 `{p['next_purchase_date']}`｜可信度 `{p.get('credibility_level', '-')}`（{p.get('source_tag', '-')}）"
                )
        if pur_on:
            kw_txt = f"（检索词：{'、'.join(derived_kws)}）" if derived_kws else ""
            if active_purchases:
                lines.append("")
                lines.append(f"### 在期有效企业自主直采需求{kw_txt}")
                for r in active_purchases[:5]:
                    lines.append(
                        f"- **{r['title']}**｜产品：{r['products']}｜数量：{r['quantity']}｜状态：`{r['end_date']}`"
                    )
            elif expired_purchases:
                lines.append(f"- **企业直采提示**{kw_txt}：检索返回的 {len(expired_purchases)} 条记录均已超过报名截止日，已自动移出活跃机会池。")
        lines.append("")

    # 数据问题发现以及处理方式
    findings_actions = [r for r in (hygiene.get("findings_and_actions") or []) if isinstance(r, Mapping)]
    if findings_actions or hygiene.get("summary_text"):
        lines.append(_sec("数据问题发现以及处理方式"))
        lines.append("")
        if hygiene.get("summary_text"):
            lines.append(f"- **核查总览**：{highlight_conclusion_markdown(hygiene['summary_text'])}")
        for fa in findings_actions:
            lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
        lines.append("")

    lines.append(_sec("近期高关注招投标 / 拟建明细 Top 8"))
    lines.append("")
    if notices:
        for n in notices[:8]:
            amt = n["amount_display"]
            lines.append(
                f"{n['index']}. **[{n['info_type']}] {n['title']}** — {n['region']}｜金额 `{amt}`｜时间 `{n['publish_date']}`｜采购方：{n['buyer']}"
            )
    else:
        lines.append("- 当前无公告明细记录。")
    lines.append("")

    if buyers:
        lines.append(_sec("主要采购方频次 Top 5"))
        lines.append("")
        for b in buyers[:5]:
            lines.append(f"- {b['name']}（出现 {b['appearances']} 次，最近 {b['latest_date']}）")
        lines.append("")

    forensics = model.get("forensics") or {}
    fk = forensics.get("summary_kpis") or {}
    f_sec_title = (
        "深度取证：长期多次中标、股权关联与疑似串标线索"
        if deep_on
        else "深度取证：长期多次中标与时序结构异常"
    )
    lines.append(_sec(f_sec_title))
    lines.append("")
    if deep_on:
        lines.append(
            f"- 长期多次中标配对 `{fk.get('repeat_winner_pairs', 0)}` 组（最长连中 `{fk.get('max_consecutive_years', 0)}` 年）｜"
            f"招中标股权/高管关联线索 `{fk.get('buyer_winner_links', 0)}` 条｜"
            f"投标人疑似串标/空壳疑点 `{fk.get('collusion_clues', 0)}` 条（深度穿透 `{fk.get('probed_entities', 0)}` 家主体）"
        )
    else:
        lines.append(
            f"- 长期多次中标配对 `{fk.get('repeat_winner_pairs', 0)}` 组（最长连中 `{fk.get('max_consecutive_years', 0)}` 年）｜"
            f"铁三角绑定 `{fk.get('triangle_bindings', 0)}` 组｜结构/时序异常 `{fk.get('structural_anomalies', 0)}` 条"
        )
    named_repeats = [r for r in (forensics.get("repeat_winners") or []) if str(r.get("buyer") or "-").strip() != "-"]
    for r in (named_repeats or (forensics.get("repeat_winners") or []))[:4]:
        lines.append(f"- **长期中标**：`{r.get('buyer', '-')}` ← `{r.get('winner', '-')}`（中标 {r.get('win_count', 0)} 次 / {r.get('years_span', '-')} / 累计 {r.get('total_amount_display', '-')}）")
    if deep_on:
        for l in (forensics.get("buyer_winner_links") or [])[:4]:
            lines.append(f"- **招中标关联 [{l.get('severity', '-')}]**：{l.get('link_type', '-')} — `{l.get('chain', '-')}`")
        for c in (forensics.get("collusion_clues") or [])[:4]:
            lines.append(f"- **疑似串标/合规疑点 [{c.get('severity', '-')}]**：{c.get('clue_type', '-')} — `{c.get('chain', '-')}`")
        all_profs = [p for p in (forensics.get("probed_profiles") or []) if isinstance(p, Mapping)]
        cur_profs = [p for p in all_profs if str(p.get("current_risk_flags") or "无") not in ("", "-", "无")]
        hist_profs = [
            p for p in all_profs
            if p not in cur_profs and str(p.get("historical_risk_flags") or "无") not in ("", "-", "无")
        ]
        if cur_profs:
            cp_txt = "；".join(f"`{p['name']}`（{p.get('current_risk_flags')}）" for p in cur_profs[:4])
            lines.append(f"- **当前/近12月风险穿透主体**（{len(cur_profs)} 家）：{cp_txt}")
        else:
            lines.append(f"- **当前/近12月风险穿透主体**：`0 家`（穿透 {len(all_profs)} 家主体近12个月均无经营异常、失信、限高或新增被执行）")
        if hist_profs:
            hp_txt = "；".join(f"`{p['name']}`（{p.get('historical_risk_flags')}）" for p in hist_profs[:4])
            lines.append(f"- **仅历史风险记录主体（12个月前，近12月无新增）**（{len(hist_profs)} 家）：{hp_txt}")
    lines.append("")

    lines.append(_sec("关键指标与术语注释"))
    lines.append("")
    for term, defn in BIDDING_GLOSSARY[:6]:
        lines.append(f"- **{term}**：{defn}")
    lines.append("")
    lines.append("---")
    lines.append("注：完整交互式筛选看板、全量术语注释与跟进表格请查看同目录 `.html` 看板与 `.xlsx` 跟进台账。")
    return "\n".join(lines).rstrip() + "\n"
