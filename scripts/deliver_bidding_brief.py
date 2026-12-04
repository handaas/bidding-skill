#!/usr/bin/env python3
"""Short IM/WeCom/Feishu-ready Markdown brief generator for bidding-skill."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping

from opportunity_model import build_bidding_opportunity_model

_CN_NUMS = ["一", "二", "三", "四", "五", "六", "七"]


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

    sec_idx = 0

    def _sec(title: str) -> str:
        nonlocal sec_idx
        num = _CN_NUMS[sec_idx] if sec_idx < len(_CN_NUMS) else str(sec_idx + 1)
        sec_idx += 1
        return f"## {num}、{title}"

    lines: List[str] = [
        f"# 标讯机会速报 · {model.get('subject_name', '-')}",
        "",
        f"> **口径说明**：{model.get('methodology_note', '-')}",
        "",
        _sec("核心概览"),
        "",
        f"- **命中公告与拟建明细**：{kpis.get('notice_count', 0)} 条（拟建项目 {kpis.get('planned_count', 0)} 条）",
    ]
    if pot_on and pur_on:
        lines.append(f"- **定期复购潜在商机**：{kpis.get('potential_count', 0)} 条｜**企业直采线索**：{kpis.get('purchase_count', 0)} 条")
    elif pot_on:
        lines.append(f"- **定期复购潜在商机**：{kpis.get('potential_count', 0)} 条")
    elif pur_on:
        lines.append(f"- **企业直采线索**：{kpis.get('purchase_count', 0)} 条")
    lines.extend([
        f"- **展示含金额合计**：{kpis.get('visible_amount_display', '-')}（含金额项目 {kpis.get('amount_disclosed_count', 0)} 条）",
        f"- **活跃采购方数**：{kpis.get('buyer_count', 0)} 家｜**涉及区域类目**：{kpis.get('region_count', 0)} 类",
    ])
    if hygiene.get("summary_text"):
        lines.append(f"- **回数质检与清洗**：{hygiene['summary_text']}")
    lines.append("")

    if opp_on and (potentials or purchases):
        sec_title = (
            "定期复购与直采线索 Top 5"
            if (pot_on and pur_on)
            else ("定期复购潜在商机 Top 5" if pot_on else "企业自主直采需求 Top 5")
        )
        lines.append(_sec(sec_title))
        lines.append("")
        if pot_on and potentials:
            for p in potentials[:5]:
                lines.append(
                    f"- **{p['enterprise']}**｜{p['subject_matter']}｜周期 `{p['cycle_label']}`｜推算下次 `{p['next_purchase_date']}`｜最近金额 `{p['latest_amount']}`（{p.get('source_tag', '-')}）"
                )
        if pur_on and purchases:
            if pot_on and potentials:
                lines.append("")
                kw_txt = f"（检索词：{'、'.join(derived_kws)}）" if derived_kws else ""
                lines.append(f"### 企业自主直采需求{kw_txt}")
            for r in purchases[:5]:
                lines.append(
                    f"- **{r['title']}**｜产品：{r['products']}｜数量：{r['quantity']}｜状态：`{r['end_date']}`"
                )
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
        else "深度取证：长期多次中标与时序结构异常（L3）"
    )
    lines.append(_sec(f_sec_title))
    lines.append("")
    if deep_on:
        lines.append(
            f"- 长期多次中标配对 `{fk.get('repeat_winner_pairs', 0)}` 组（最长连中 `{fk.get('max_consecutive_years', 0)}` 年）｜"
            f"招中标股权/高管关联线索 `{fk.get('buyer_winner_links', 0)}` 条｜"
            f"投标人疑似串标/空壳疑点 `{fk.get('collusion_clues', 0)}` 条（跨 MCP 深挖 `{fk.get('probed_entities', 0)}` 家主体）"
        )
    else:
        lines.append(
            f"- 长期多次中标配对 `{fk.get('repeat_winner_pairs', 0)}` 组（最长连中 `{fk.get('max_consecutive_years', 0)}` 年）｜"
            f"铁三角绑定 `{fk.get('triangle_bindings', 0)}` 组｜结构/时序异常 `{fk.get('structural_anomalies', 0)}` 条"
        )
    for r in (forensics.get("repeat_winners") or [])[:4]:
        lines.append(f"- **长期中标**：`{r.get('buyer', '-')}` ← `{r.get('winner', '-')}`（中标 {r.get('win_count', 0)} 次 / {r.get('years_span', '-')} / 累计 {r.get('total_amount_display', '-')}）")
    if deep_on:
        for l in (forensics.get("buyer_winner_links") or [])[:4]:
            lines.append(f"- **招中标关联 [{l.get('severity', '-')}]**：{l.get('link_type', '-')} — `{l.get('chain', '-')}`")
        for c in (forensics.get("collusion_clues") or [])[:4]:
            lines.append(f"- **疑似串标/合规疑点 [{c.get('severity', '-')}]**：{c.get('clue_type', '-')} — `{c.get('chain', '-')}`")
    lines.append("")

    lines.append("---")
    lines.append("注：完整交互式筛选看板与 CRM 跟踪表格请查看同目录 `.html` 雷达看板与 `.xlsx` 作战台账。")
    return "\n".join(lines).rstrip() + "\n"
