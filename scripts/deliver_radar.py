#!/usr/bin/env python3
"""Offline interactive Opportunity Radar Cockpit HTML generator for bidding-skill."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping, Sequence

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
        if b and w:
            if b not in buyers:
                buyers.append(b)
            if w not in winners:
                winners.append(w)
    for l in bw_links[:4]:
        b, w = str(l.get("buyer") or "").strip(), str(l.get("winner") or "").strip()
        if b and w:
            if b not in buyers:
                buyers.append(b)
            if w not in winners:
                winners.append(w)
    for c in collusions[:4]:
        a, b_ent = str(c.get("entity_a") or "").strip(), str(c.get("entity_b") or "").strip()
        if a and a not in winners:
            winners.append(a)
        if b_ent and b_ent not in winners:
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
    for r in repeats[:8]:
        b, w = str(r.get("buyer") or ""), str(r.get("winner") or "")
        if b in b_pos and w in w_pos:
            x1, y1 = b_pos[b]
            x2, y2 = w_pos[w]
            sw = min(4.5, 1.2 + float(r.get("win_count") or 1) * 0.5)
            parts.append(f'<line x1="{x1 + 110}" y1="{y1}" x2="{x2 - 8}" y2="{y2}" stroke="#0284c7" stroke-width="{sw:.1f}" opacity="0.55"/>')
    for l in bw_links[:6]:
        b, w = str(l.get("buyer") or ""), str(l.get("winner") or "")
        if b in b_pos and w in w_pos:
            x1, y1 = b_pos[b]
            x2, y2 = w_pos[w]
            parts.append(f'<line x1="{x1 + 110}" y1="{y1}" x2="{x2 - 8}" y2="{y2}" stroke="#dc2626" stroke-width="2.4" stroke-dasharray="5,3"/>')
    for c in collusions[:6]:
        a, b_ent = str(c.get("entity_a") or ""), str(c.get("entity_b") or "")
        if a in w_pos and b_ent in w_pos and a != b_ent:
            x1, y1 = w_pos[a]
            x2, y2 = w_pos[b_ent]
            cx = 835
            parts.append(f'<path d="M {x1 + 220} {y1} Q {cx} {(y1 + y2) / 2:.1f} {x2 + 220} {y2}" fill="none" stroke="#d97706" stroke-width="2" stroke-dasharray="4,2"/>')
    for name, (x, y) in b_pos.items():
        lbl = _esc(name[:16] + ("…" if len(name) > 16 else ""))
        parts.append(f'<rect x="16" y="{y - 13:.1f}" width="250" height="26" rx="6" fill="#e8f2fc" stroke="#0f3a6e" stroke-width="1"/>')
        parts.append(f'<text x="24" y="{y + 4:.1f}" font-size="11" fill="#0f3a6e">{lbl}</text>')
    for name, (x, y) in w_pos.items():
        lbl = _esc(name[:16] + ("…" if len(name) > 16 else ""))
        parts.append(f'<rect x="{x}" y="{y - 13:.1f}" width="230" height="26" rx="6" fill="#ffffff" stroke="#0284c7" stroke-width="1"/>')
        parts.append(f'<text x="{x + 8}" y="{y + 4:.1f}" font-size="11" fill="#0f172a">{lbl}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _chart_block(title: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    return (
        '<div class="chart-card">'
        f'<div class="panel-title">{_esc(title)}</div>'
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


def render_radar_html(payload: Mapping[str, Any]) -> str:
    """Render standalone offline Opportunity Radar Cockpit HTML with static SVGs."""
    core = payload.get("core_analysis") or {}
    model = core.get("bidding_opportunities") or build_bidding_opportunity_model(
        payload, dry_run=bool((payload.get("data_source") or {}).get("dry_run"))
    )
    kpis = model.get("kpis") or {}
    notices: List[Dict[str, Any]] = list(model.get("notice_records") or [])
    potentials: List[Dict[str, Any]] = list(model.get("potential_opportunities") or [])
    purchases: List[Dict[str, Any]] = list(model.get("purchase_leads") or [])
    buyers: List[Dict[str, Any]] = list(model.get("buyer_summary") or [])
    forensics: Mapping[str, Any] = model.get("forensics") or {}
    f_kpis: Mapping[str, Any] = forensics.get("summary_kpis") or {}
    f_repeats: List[Dict[str, Any]] = list(forensics.get("repeat_winners") or [])
    f_bw_links: List[Dict[str, Any]] = list(forensics.get("buyer_winner_links") or [])
    f_collusions: List[Dict[str, Any]] = list(forensics.get("collusion_clues") or [])
    f_anomalies: List[Dict[str, Any]] = list(forensics.get("structural_anomalies") or [])
    enabled: Mapping[str, Any] = model.get("enabled_modules") or {}
    pot_on = bool(enabled.get("potential_enabled", bool(potentials)))
    pur_on = bool(enabled.get("purchase_enabled", bool(purchases)))
    opp_on = pot_on or pur_on
    deep_on = bool(enabled.get("deep_probe_enabled", True))
    hygiene: Mapping[str, Any] = model.get("data_hygiene") or (payload.get("data_source") or {}).get("data_hygiene") or {}
    derived_kws: List[str] = list(model.get("derived_product_keywords") or [])

    subject_name = str(model.get("subject_name") or "招投标")
    types_opt = sorted({str(n.get("info_type") or "") for n in notices if n.get("info_type") not in (None, "", "-")})
    regions_opt = sorted({str(n.get("region_province") or "") for n in notices if n.get("region_province") not in (None, "", "未标注地区")})

    chart_blocks = [_chart_block(t, k, s) for t, k, s in _chart_specs(model)]
    if not chart_blocks:
        qr = (payload.get("data_source") or {}).get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        chart_blocks.append(
            _chart_block(
                "标讯维度证据覆盖度（不依据样本推算中标率）",
                "gauge",
                {"type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 节）"},
            )
        )
    charts_html = f'<section class="charts-grid">{"".join(chart_blocks)}</section>'

    opp_section_html = ""
    if opp_on:
        pot_block_html = ""
        if pot_on:
            if potentials:
                pot_cards = "".join(
                    '<div class="opp-card">'
                    f'<div class="opp-head"><strong>{_esc(p["enterprise"])}</strong>'
                    f'<span class="badge badge-accent">{_esc(p["cycle_label"])} · 预计 {_esc(p["next_purchase_date"])}</span></div>'
                    f'<div class="opp-meta">标的：{_esc(p["subject_matter"])} | 类型：{_esc(p["project_type"])} | 历史{_esc(p["bidding_count"])}次 | 均值 {_esc(p["avg_total_volume"])} | 最近金额 {_esc(p["latest_amount"])}</div>'
                    f'<div class="opp-sub">近3次：{_esc(p["recent_3_dates"])} | 来源：{_esc(p.get("source_tag", "-"))} | 最近公告：{_esc(p["latest_title"])}</div>'
                    '</div>'
                    for p in potentials[:12]
                )
                pot_block_html = f'<div class="opp-grid">{pot_cards}</div>'
            else:
                pot_block_html = '<div class="empty-tip">已按当前口径检索，暂未命中高相关周期性复购甲方记录。</div>'

        pur_block_html = ""
        if pur_on and purchases:
            pur_rows = "".join(
                f"<tr><td>{_esc(r['index'])}</td><td><strong>{_esc(r['title'])}</strong></td><td>{_esc(r['products'])}</td><td>{_esc(r['address'])}</td><td>{_esc(r['quantity'])}</td><td>{_esc(r['publish_date'])} / {_esc(r['end_date'])}</td></tr>"
                for r in purchases[:12]
            )
            kw_badge = f"（检索词：{_esc('、'.join(derived_kws))}）" if derived_kws else ""
            pur_block_html = (
                '<div class="subtable-wrap">'
                f'<div class="panel-title">企业自主直采需求线索（{len(purchases)} 条）{kw_badge}</div>'
                '<table><thead><tr><th>#</th><th>直采标题</th><th>采购产品</th><th>地区</th><th>采购数量</th><th>发布 / 截止状态</th></tr></thead>'
                f'<tbody>{pur_rows}</tbody></table></div>'
            )

        if pot_on and pur_on:
            opp_title = f"定期复购潜在商机池与直采需求（复购 {len(potentials)} 条 / 直采 {len(purchases)} 条）"
        elif pot_on:
            opp_title = f"定期复购潜在商机池（{len(potentials)} 条）"
        else:
            opp_title = f"企业自主直采需求线索（{len(purchases)} 条）"

        if pot_block_html or pur_block_html:
            opp_section_html = (
                '<section class="opp-section">'
                f'<div class="panel-title">{opp_title}</div>'
                f'{pot_block_html}{pur_block_html}'
                '</section>'
            )

    if buyers:
        buyer_badges = "".join(
            f'<span class="buyer-pill">{_esc(b["name"])} · {b["appearances"]}次</span>'
            for b in buyers[:12]
        )
    else:
        buyer_badges = '<span class="muted">样本未返回明确采购方名称</span>'

    # Deep Forensics HTML panels (hide L4 sections completely when deep_on is False)
    forensic_svg = _render_forensic_network_svg(
        f_repeats, f_bw_links if deep_on else [], f_collusions if deep_on else []
    )
    rep_rows_html = "".join(
        f"<tr><td><strong>{_esc(r.get('buyer'))}</strong></td><td>{_esc(r.get('winner'))}</td>"
        f"<td><strong>{r.get('win_count', 0)} 次</strong></td><td>{_esc(r.get('buyer_win_share_pct'))}</td>"
        f"<td>{_esc(r.get('years_span'))}</td><td>{_esc(r.get('total_amount_display'))}</td>"
        f"<td><span class='badge'>{_esc(r.get('tag'))}</span></td></tr>"
        for r in f_repeats[:20]
    ) or "<tr><td colspan='7' style='color:var(--muted)'>当前样本暂未聚合到明确的招标方-中标方配对。</td></tr>"

    bw_cards_html = "".join(
        f"<div class='opp-card' style='border-left:4px solid {'#dc2626' if l.get('severity')=='高关注' else '#d97706'};'>"
        f"<div class='opp-head'><strong>{_esc(l.get('buyer'))} ↔ {_esc(l.get('winner'))}</strong>"
        f"<span class='badge badge-accent'>{_esc(l.get('link_type'))} · {_esc(l.get('severity'))}</span></div>"
        f"<div class='opp-meta'><strong>穿透证据链：</strong><code>{_esc(l.get('chain'))}</code></div>"
        f"<div class='opp-sub'>{_esc(l.get('detail'))}</div></div>"
        for l in f_bw_links[:12]
    ) or "<div class='empty-tip'>在已穿透的招中标主体范围内，暂未发现直接或 1–4 级间接股权/人员交叉。</div>"

    col_cards_html = "".join(
        f"<div class='opp-card' style='border-left:4px solid {'#dc2626' if c.get('severity')=='高关注' else '#d97706'};'>"
        f"<div class='opp-head'><strong>{_esc(c.get('entity_a'))} ⇄ {_esc(c.get('entity_b'))}</strong>"
        f"<span class='badge badge-accent'>{_esc(c.get('clue_type'))} · {_esc(c.get('severity'))}</span></div>"
        f"<div class='opp-meta'><strong>核查证据链：</strong><code>{_esc(c.get('chain'))}</code></div>"
        f"<div class='opp-sub'>{_esc(c.get('detail'))}</div></div>"
        for c in f_collusions[:12]
    ) or "<div class='empty-tip'>在已探测的同标/同甲方竞争主体范围内，暂未发现交叉股权、同址同电或突击空壳疑点。</div>"

    anom_pills_html = "".join(
        f"<div class='opp-card'><div class='opp-head'><strong>{_esc(a.get('project_title'))}</strong>"
        f"<span class='badge'>{_esc(a.get('anomaly_type'))} · {_esc(a.get('severity'))}</span></div>"
        f"<div class='opp-meta'>{_esc(a.get('detail'))}（{_esc(a.get('publish_date'))}）</div></div>"
        for a in f_anomalies[:8]
    ) or "<div class='empty-tip'>暂未触发超短投标窗口、紧贴法定门槛或短期拆单提示。</div>"

    l4_kpi_html = (
        f'<div class="kpi"><div class="label">招中标股权/人员关联线索</div><div class="val" style="color:#dc2626;">{f_kpis.get("buyer_winner_links", 0)} 条</div><div class="hint">跨工商1–4级穿透及高管比对</div></div>'
        f'<div class="kpi"><div class="label">投标人疑似串标/合规疑点</div><div class="val" style="color:#d97706;">{f_kpis.get("collusion_clues", 0)} 条</div><div class="hint">已深挖 {f_kpis.get("probed_entities", 0)} 家核心主体</div></div>'
    ) if deep_on else ""

    l4_blocks_html = (
        '<div style="font-weight:700;font-size:13px;margin:8px 0 6px;">1. 招标方 ↔ 中标方深层股权/实控人/高管关联线索</div>'
        f'<div class="opp-grid" style="margin-bottom:12px;">{bw_cards_html}</div>'
        '<div style="font-weight:700;font-size:13px;margin:8px 0 6px;">2. 同标/同甲方投标主体疑似围串标与合规疑点</div>'
        f'<div class="opp-grid" style="margin-bottom:12px;">{col_cards_html}</div>'
    ) if deep_on else ""

    f_title = (
        "深度取证：长期多次中标、招中标股权穿透（1–4级）与疑似串标核验"
        if deep_on
        else "深度取证：长期多次中标黏性与时序结构异常分析（L3）"
    )
    rep_sec_num = "3" if deep_on else "1"
    anom_sec_num = "4" if deep_on else "2"

    sub_opp_part = f" | 定期复购线索：{kpis.get('potential_count', 0)} 条" if pot_on else ""
    if pur_on:
        sub_opp_part += f" | 直采线索：{kpis.get('purchase_count', 0)} 条"

    if pot_on and pur_on:
        opp_kpi_card_html = f'<div class="kpi"><div class="label">定期复购 / 直采线索</div><div class="val">{kpis.get("potential_count", 0)} / {kpis.get("purchase_count", 0)} 条</div><div class="hint">周期预测窗口 + 企业直采</div></div>'
    elif pot_on:
        opp_kpi_card_html = f'<div class="kpi"><div class="label">定期复购潜在商机</div><div class="val">{kpis.get("potential_count", 0)} 条</div><div class="hint">历史周期复购与预测窗口</div></div>'
    elif pur_on:
        opp_kpi_card_html = f'<div class="kpi"><div class="label">企业自主直采线索</div><div class="val">{kpis.get("purchase_count", 0)} 条</div><div class="hint">按核心产品标的词检索</div></div>'
    else:
        opp_kpi_card_html = ""

    hygiene_banner_html = (
        f'<div class="notice"><strong>MCP 回数质检与清洗：</strong>{_esc(hygiene.get("summary_text"))}</div>'
        if hygiene.get("summary_text")
        else ""
    )

    init_rows_html = "".join(
        f"<tr><td>{n['index']}</td><td><strong>{_esc(n['title'])}</strong></td>"
        f"<td><span class='badge'>{_esc(n['info_type'])}</span></td>"
        f"<td>{_esc(n['role_or_project_type'])}</td><td>{_esc(n['region'])}</td>"
        f"<td>{_esc(n['amount_display'])}</td><td>{_esc(n['publish_date'])}</td>"
        f"<td>{_esc(n['buyer'])}</td></tr>"
        for n in notices[:60]
    ) or "<tr><td colspan='8'>当前条件下无公告记录</td></tr>"

    notices_json = json.dumps(notices, ensure_ascii=False).replace("<", "\\u003c").replace("</script", "<\\/script")
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""
    status_label = "样例演练" if (payload.get("data_source") or {}).get("dry_run") else "真实采集"

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(subject_name)} · 标讯机会雷达看板</title>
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
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;background:var(--bg);color:var(--ink);line-height:1.5;}}
.topbar{{background:linear-gradient(120deg,#0b2952,#0f4c81);color:#fff;padding:18px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}}
.sub{{font-size:12px;opacity:.88;margin-top:4px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.btn:hover{{background:rgba(255,255,255,.22);}}
.wrap{{max-width:1360px;margin:0 auto;padding:18px 20px 40px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--card);border-left:4px solid var(--accent);border-radius:8px;padding:10px 14px;font-size:12px;color:var(--muted);border-top:1px solid var(--border);border-right:1px solid var(--border);border-bottom:1px solid var(--border);}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px 16px;}}
.kpi .label{{font-size:12px;color:var(--muted);}}
.kpi .val{{font-size:22px;font-weight:700;color:var(--accent);margin:4px 0;}}
.kpi .hint{{font-size:11px;color:var(--muted);}}
.filter-bar{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 14px;display:flex;flex-wrap:wrap;gap:10px;align-items:end;}}
.fgroup{{display:flex;flex-direction:column;gap:4px;min-width:150px;}}
.fgroup label{{font-size:11px;color:var(--muted);font-weight:600;}}
.fgroup select,.fgroup input{{padding:7px 10px;border:1px solid var(--border);border-radius:6px;background:var(--bg);color:var(--ink);font-size:12px;}}
.fcheck{{display:flex;align-items:center;gap:6px;font-size:12px;padding-bottom:6px;}}
.charts-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:14px;}}
.chart-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.panel-title{{font-size:14px;font-weight:700;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;}}
.opp-section,.table-card,.buyer-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.opp-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:10px;margin-top:8px;}}
.opp-card{{border:1px solid var(--border);border-radius:8px;padding:10px 12px;background:var(--bg);}}
.opp-head{{display:flex;justify-content:space-between;gap:8px;align-items:center;margin-bottom:4px;}}
.opp-meta,.opp-sub{{font-size:12px;color:var(--muted);margin-top:3px;}}
.buyer-pills{{display:flex;flex-wrap:wrap;gap:8px;}}
.buyer-pill{{background:var(--badge);color:var(--badge-fg);padding:4px 10px;border-radius:999px;font-size:12px;font-weight:600;}}
.subtable-wrap{{margin-top:14px;overflow-x:auto;}}
.table-card{{overflow-x:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
tr:hover td{{background:rgba(2,132,199,.06);}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.badge-accent{{background:#fef3c7;color:#92400e;}}
.empty-tip{{font-size:12px;color:var(--muted);padding:8px 0;}}
@media print{{.filter-bar,.actions{{display:none !important;}}}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <h1>{_esc(subject_name)} · 标讯机会雷达看板</h1>
    <div class="sub">运行模式：{_esc(model.get('mode'))} | 公告与拟建明细：{kpis.get('notice_count', 0)} 条{sub_opp_part} | 状态：{_esc(status_label)}</div>
  </div>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换暗夜/晴空</button>
    <button class="btn" id="btnReset" type="button">重置筛选</button>
    <button class="btn" id="btnCsv" type="button">导出筛选 CSV</button>
    <button class="btn" onclick="window.print()" type="button">打印 / 存PDF</button>
  </div>
</header>
<main class="wrap">
  <div class="notice"><strong>口径与边界：</strong>{_esc(model.get('methodology_note'))}</div>
  {hygiene_banner_html}
  <section class="kpi-grid">
    <div class="kpi"><div class="label">当前命中明细</div><div class="val" id="kpiCount">{kpis.get('notice_count', 0)} 条</div><div class="hint">含公开公告与拟建项目</div></div>
    <div class="kpi"><div class="label">筛选含金额合计</div><div class="val" id="kpiAmount">{_esc(kpis.get('visible_amount_display', '-'))}</div><div class="hint">仅累计明确披露金额项目</div></div>
    {opp_kpi_card_html}
    <div class="kpi"><div class="label">去重采购方 / 覆盖省区</div><div class="val" id="kpiBuyers">{kpis.get('buyer_count', 0)} 家 / {kpis.get('region_count', 0)} 类</div><div class="hint">基于本报告样本统计</div></div>
  </section>
  <section class="filter-bar">
    <div class="fgroup"><label>公告类型</label><select id="fType"><option value="">全部类型</option>{"".join(f"<option value='{_esc(x)}'>{_esc(x)}</option>" for x in types_opt)}</select></div>
    <div class="fgroup"><label>项目省份/区域</label><select id="fRegion"><option value="">全部地区</option>{"".join(f"<option value='{_esc(x)}'>{_esc(x)}</option>" for x in regions_opt)}</select></div>
    <div class="fgroup"><label>最低项目金额(万元)</label><input id="fMinAmt" type="number" min="0" step="10" placeholder="如 100"></div>
    <div class="fgroup" style="flex:1;min-width:200px;"><label>标题/标的/采购方关键词</label><input id="fKw" type="text" placeholder="搜索项目标题、设备或业主单位..."></div>
    <label class="fcheck"><input id="fOnlyAmt" type="checkbox"> 仅看含金额项目</label>
  </section>
  {charts_html}
  {opp_section_html}
  <section class="buyer-card">
    <div class="panel-title">{f_title}</div>
    <div class="notice" style="margin-bottom:10px;"><strong>取证合规声明：</strong>{_esc(forensics.get('methodology') or '关联穿透与疑似串标线索仅作客观工商/公告比对提示，供人工审计核验，不构成违规定性。')}</div>
    <div class="kpi-grid" style="margin-bottom:12px;">
      <div class="kpi"><div class="label">多次中标黏性配对</div><div class="val">{f_kpis.get('repeat_winner_pairs', 0)} 组</div><div class="hint">最长跨年连中 {f_kpis.get('max_consecutive_years', 0)} 年</div></div>
      <div class="kpi"><div class="label">铁三角绑定 / 异常信号</div><div class="val">{f_kpis.get('triangle_bindings', 0)} / {f_kpis.get('structural_anomalies', 0)}</div><div class="hint">代理共现 / 窗口与门槛异常</div></div>
      {l4_kpi_html}
    </div>
    {forensic_svg}
    {l4_blocks_html}
    <div style="font-weight:700;font-size:13px;margin:8px 0 6px;">{rep_sec_num}. 长期多次中标与跨年黏性台账（Top 20）</div>
    <div style="overflow-x:auto;margin-bottom:12px;">
      <table><thead><tr><th>采购方（甲方）</th><th>中标方（乙方）</th><th>中标次数</th><th>占甲方样本比</th><th>跨年连中轨迹</th><th>累计披露金额</th><th>特征</th></tr></thead><tbody>{rep_rows_html}</tbody></table>
    </div>
    <div style="font-weight:700;font-size:13px;margin:8px 0 6px;">{anom_sec_num}. 时序窗口与门槛结构异常提示</div>
    <div class="opp-grid">{anom_pills_html}</div>
  </section>
  <section class="buyer-card">
    <div class="panel-title">活跃采购方 / 业主聚类（{len(buyers)} 家）</div>
    <div class="buyer-pills">{buyer_badges}</div>
  </section>
  <section class="table-card">
    <div class="panel-title">标讯公告与拟建项目交互台账（<span id="tblCount">{len(notices)}</span> 条）</div>
    <table>
      <thead><tr><th>#</th><th>公告/项目标题</th><th>公告类型</th><th>角色/类型</th><th>地区</th><th>项目金额</th><th>发布时间</th><th>采购单位</th></tr></thead>
      <tbody id="tblBody">{init_rows_html}</tbody>
    </table>
  </section>
</main>
<script>
const ALL_NOTICES = {notices_json};
(function(){{
  const elType=document.getElementById('fType'), elReg=document.getElementById('fRegion'),
        elMin=document.getElementById('fMinAmt'), elKw=document.getElementById('fKw'),
        elAmt=document.getElementById('fOnlyAmt'), tbody=document.getElementById('tblBody');
  let filtered = ALL_NOTICES.slice();
  function esc(s){{return String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));}}
  function render(){{
    const tp=elType.value, rg=elReg.value, minA=parseFloat(elMin.value||'0')||0,
          kw=elKw.value.trim().toLowerCase(), onlyAmt=elAmt.checked;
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
    tbody.innerHTML = filtered.length ? filtered.slice(0,200).map(n=>`<tr><td>${{n.index}}</td><td><strong>${{esc(n.title)}}</strong><div style="font-size:11px;color:var(--muted)">标的：${{esc(n.subject_matter)}}</div></td><td><span class="badge">${{esc(n.info_type)}}</span></td><td>${{esc(n.role_or_project_type)}}</td><td>${{esc(n.region)}}</td><td>${{esc(n.amount_display)}}</td><td>${{esc(n.publish_date)}}</td><td>${{esc(n.buyer)}}</td></tr>`).join('') : "<tr><td colspan='8'>无匹配筛选条件的标讯记录</td></tr>";
  }}
  [elType,elReg,elMin,elKw,elAmt].forEach(el=>el.addEventListener('input',render));
  elAmt.addEventListener('change',render);
  document.getElementById('btnReset').onclick=()=>{{elType.value='';elReg.value='';elMin.value='';elKw.value='';elAmt.checked=false;render();}};
  document.getElementById('btnTheme').onclick=()=>document.body.classList.toggle('theme-dark');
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
