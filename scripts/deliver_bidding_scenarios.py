#!/usr/bin/env python3
"""Bespoke V2 multi-format deliverables for `compare` and `market` bidding scenarios.

Generates all four synchronized outputs reusing bidding-skill's institutional
design tokens, offline ECharts SVG pre-rendering, and Playwright Retina DOCX charts:
  1. Flagship Dual-Mode HTML (Interactive Board + native @media print A4/PDF)
  2. Multi-sheet Excel Workbook (.xlsx)
  3. Editable Word Report (.docx) with full-bleed cover & 2x Retina figures
  4. Executive IM Markdown Brief (.md)
"""
from __future__ import annotations

import html
import pathlib
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.shared import Cm, Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from bidding_scenarios import build_compare_data_insights, compare_report_metrics, get_scenario_meta, market_monthly_count_copy, resolve_scenario_mode
from bidding_visuals import (
    BIDDING_GLOSSARY,
    highlight_conclusion_html,
    highlight_conclusion_markdown,
    render_bidding_visuals_css,
    render_caliber_bento_html,
    render_data_issues_html,
    render_glossary_html,
    render_section_header_html,
    sanitize_scope_copy,
)
from deliver_bidding_docx import (
    _MUTED,
    _NAVY,
    _add_cover_page,
    _add_figure_block,
    _add_section_heading,
    _add_styled_table,
    _add_sub_heading,
    _build_cover_bg_svg,
    _clean_text,
    _extract_labeled_svgs,
    _rasterize_svgs_to_png_bytes,
    _style_run,
)
from deliver_bidding_workbook import (
    ACCENT_FILL,
    BODY_FONT,
    BOLD_FONT,
    MUTED_FONT,
    NAVY_FILL,
    SUB_FILL,
    THIN_BORDER,
    TITLE_FONT,
    _style_header,
    _write_rows,
)
from static_charts import embed_static_charts

_CN_NUMS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]

_SCENARIO_GLOSSARY: Dict[str, List[Tuple[str, str]]] = {
    "compare": [
        ("全量历史中标统计", "基于公开招投标中标聚合统计得到的企业历年中标频次、金额档位、省份分布与核心标的占比，用于衡量长期中标基本盘。"),
        ("百万级大单占比（推算）", "按金额已披露的项目统计，100 万元及以上两档次数之和除以全部分档次数。各档次数不全时，以两档公开占比之和估算。"),
        ("重合终端甲方", "在各竞品近期中标明细中，自动剔除招标代理机构与项目管理公司后，由两家及以上竞品共同中标过的真实终端采购单位（如医院、高校、企事业单位）。"),
        ("样本单方中标甲方", "在本次可核对的确认中标样本中，仅观察到一家对标企业中标的采购单位。"),
        ("五维竞争力雷达（相对得分）", "以参与对标企业中各维度最大值为 100 分进行相对归一化计算的综合对照视图，反映同行间相对强弱而非绝对行业排名。"),
        ("招标代理机构过滤", "部分公告将代理公司登记在采购方字段中；分析重合客群时已通过规范词典自动剥离代理机构，避免把共用同一代理误判为共用终端客户。"),
    ],
    "market": [
        ("12个月月度景气切片", "按连续 12 个自然月分别统计行业公开标讯总量构成的景气度曲线，用于识别季节性采购高峰与半年期需求扩张/回落趋势。"),
        ("全市场四档金额区间", "由于公开标讯检索列表默认不展示单项目金额，采用四档金额区间（100万以下/100–500万/500–2000万/2000万以上）分别统计总量，还原行业价格带结构。"),
        ("甲方机构类型归类", "优先采信公开采购单位自带的机构分类标签（政府机关、教育单位、金融企业、国央企等），并对未标注单位按规范名称词典补全归类。"),
        ("中标玩家集中度（CR3/CR5）", "在含明确中标人的近期结果公告样本中，排名前 3 / 前 5 家中标企业合计中标次数占样本总中标人次的推算比例，用于衡量竞争集中度。"),
        ("重点中标额详情补齐", "对近期核心中标公告逐条穿透公告详情页，提取真实中标金额与细化标的物，弥补检索列表页未直接返回金额的局限。"),
        ("跨平台转载与阶段去重", "自动剔除不同招采网站同步转载的重复公告与同项目多阶段冗余条目，避免同一项目被重复计入区域或甲方热度。"),
    ],
}

_INTERACTIVE_JS = r"""
function filterTableRows(inputId, bodyId, selId, selCol){
  var q = (document.getElementById(inputId) ? document.getElementById(inputId).value : '').trim().toLowerCase();
  var sv = (selId && document.getElementById(selId)) ? document.getElementById(selId).value : '';
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var filtering = !!(q || sv);
  var shown = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    if(tr.classList.contains('empty-row')) return;
    var okQ = !q || tr.textContent.toLowerCase().indexOf(q) >= 0;
    var okS = true;
    if(sv && typeof selCol === 'number'){
      var td = tr.children[selCol];
      okS = td ? td.textContent.trim().indexOf(sv) >= 0 : false;
    }
    var okFold = filtering || tr.getAttribute('data-expanded') === '1' || !tr.classList.contains('row-extra');
    var vis = okQ && okS && okFold;
    tr.style.display = vis ? 'table-row' : 'none';
    if(vis) shown++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + shown + ' 条';
}

function toggleFoldRows(bodyId, btn){
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var nextOpen = btn.getAttribute('data-open') !== '1';
  btn.setAttribute('data-open', nextOpen ? '1' : '0');
  tbody.querySelectorAll('tr.row-extra').forEach(function(tr){
    tr.setAttribute('data-expanded', nextOpen ? '1' : '0');
    tr.style.display = nextOpen ? 'table-row' : 'none';
  });
  var tot = btn.getAttribute('data-total') || '';
  var lim = btn.getAttribute('data-limit') || '20';
  btn.textContent = nextOpen ? ('收起至前 ' + lim + ' 条') : ('展开全部 ' + tot + ' 条');
  var vis = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    if(!tr.classList.contains('empty-row') && window.getComputedStyle(tr).display !== 'none') vis++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + vis + ' 条';
}

function exportScenarioCsv(tableId, filename){
  var tbl = document.getElementById(tableId);
  if(!tbl) return;
  var rows = [];
  tbl.querySelectorAll('tr').forEach(function(tr){
    if(tr.classList.contains('empty-row')) return;
    if(tr.style.display === 'none' && !tr.classList.contains('row-extra')) return;
    var cols = [];
    tr.querySelectorAll('th,td').forEach(function(cell){
      var t = (cell.textContent || '').replace(/\s+/g, ' ').trim().replace(/"/g, '""');
      cols.push('"' + t + '"');
    });
    if(cols.length) rows.push(cols.join(','));
  });
  var blob = new Blob(['\uFEFF' + rows.join('\n')], {type: 'text/csv;charset=utf-8;'});
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 300);
}

(function(){
  if(typeof echarts === 'undefined' || typeof handaasChartOption !== 'function') return;
  var charts = [];
  document.querySelectorAll('.chart-frame').forEach(function(frame){
    var c = frame.querySelector('.chart-canvas');
    if(!c) return;
    try{
      var spec = JSON.parse(c.getAttribute('data-spec') || 'null');
      var opt = handaasChartOption(spec);
      if(!opt) return;
      var inst = echarts.init(c);
      inst.setOption(opt);
      frame.setAttribute('data-chart-state', 'ready');
      charts.push(inst);
    }catch(e){}
  });
  if(charts.length){
    window.addEventListener('resize', function(){
      charts.forEach(function(ch){ try{ ch.resize(); }catch(e){} });
    });
  }
})();
"""


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


def _render_scenario_glossary_html(glossary: Sequence[Tuple[str, str]]) -> str:
    items = "".join(
        f'<div class="bv-gloss-item"><div class="bv-gloss-term">{_esc(term)}</div><div class="bv-gloss-def">{_esc(defn)}</div></div>'
        for term, defn in glossary
    )
    return f'<div class="bv-wrap"><div class="bv-gloss-grid">{items}</div></div>'


def _chart_card_html(title: str, subtitle: str, spec: Mapping[str, Any]) -> str:
    import json
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    sub = f'<div class="chart-sub">{_esc(subtitle)}</div>' if subtitle else ""
    return (
        '<div class="chart-card">'
        f'<div class="panel-title"><span>{_esc(title)}</span><span class="badge">ECharts</span></div>'
        f'{sub}'
        f'<div class="chart-canvas" data-chart="{_esc(spec.get("type", "bar"))}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _exec_strip_html(cards: Sequence[Mapping[str, Any]], gen_date: str, tag_label: str) -> str:
    parts: List[str] = []
    for c in cards[:4]:
        tone = str(c.get("tone") or "navy")
        cls = f"exec-card tone-{tone}" if tone in ("accent", "warn", "ok", "risk") else "exec-card"
        parts.append(
            f'<div class="{cls}">'
            f'<div class="exec-head"><span class="exec-tag">{_esc(c.get("tag", "核心结论"))}</span>'
            f'<strong class="exec-title">{_esc(c.get("title", ""))}</strong></div>'
            f'<div class="exec-body">{highlight_conclusion_html(c.get("body", ""))}</div>'
            '</div>'
        )
    return (
        '<section class="exec-strip" id="sec-exec">'
        '<div class="exec-strip-head">'
        f'<span class="exec-strip-pill">{_esc(tag_label)}</span>'
        f'<span class="exec-strip-meta">数据生成日期：{gen_date} ｜ 结构化交叉核验</span>'
        '</div>'
        f'<div class="exec-grid">{"".join(parts)}</div>'
        '</section>'
    )


def _scenario_html_shell(
    *,
    title: str,
    subject_name: str,
    hero_sub: str,
    hero_pill: str,
    nav_links: Sequence[Tuple[str, str]],
    body_html: str,
) -> str:
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""
    visuals_css = render_bidding_visuals_css(variant="radar")
    nav_html = (
        '<nav class="bv-quicknav" aria-label="板块快速导航"><div class="bv-quicknav-inner">'
        '<span style="font-size:11.5px;font-weight:700;color:var(--muted);">板块直达：</span>'
        + "".join(f'<a class="bv-qlink" href="{h}">{_esc(l)}</a>' for h, l in nav_links)
        + '</div></nav>'
    )
    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)}</title>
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
.sub{{font-size:12px;opacity:.9;margin-top:5px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn:hover{{background:rgba(255,255,255,.24);}}
.btn-primary{{background:#ffffff;color:#0b2952;border-color:#ffffff;font-weight:700;}}
.btn-mini{{border:1px solid var(--border);background:var(--bg);color:var(--ink);padding:4px 10px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn-mini:hover{{background:var(--navy);color:#fff;border-color:var(--navy);}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 44px;display:flex;flex-direction:column;gap:16px;}}
.exec-strip{{background:var(--card);border:1px solid var(--border);border-top:4px solid var(--navy);border-radius:11px;padding:15px 18px;box-shadow:0 3px 12px rgba(15,23,42,.04);scroll-margin-top:54px;}}
.exec-strip-head{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:11px;}}
.exec-strip-pill{{background:var(--navy);color:#fff;padding:3px 12px;border-radius:999px;font-size:12px;font-weight:800;}}
.exec-strip-meta{{font-size:11.5px;color:var(--muted);font-weight:600;}}
.exec-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px;}}
@media (max-width:860px){{.exec-grid{{grid-template-columns:1fr;}}}}
.exec-card{{background:var(--bg);border:1px solid var(--border);border-left:4px solid var(--navy);border-radius:9px;padding:11px 13px;display:flex;flex-direction:column;gap:6px;}}
.exec-card.tone-accent{{border-left-color:#0284c7;}}.exec-card.tone-warn{{border-left-color:#d97706;}}.exec-card.tone-ok{{border-left-color:#16a34a;}}.exec-card.tone-risk{{border-left-color:#dc2626;}}
.exec-head{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}}
.exec-tag{{background:var(--badge);color:var(--badge-fg);padding:2px 8px;border-radius:4px;font-size:10.5px;font-weight:800;white-space:nowrap;}}
.exec-card.tone-warn .exec-tag{{background:#fef3c7;color:#92400e;}}
.exec-card.tone-ok .exec-tag{{background:#dcfce7;color:#166534;}}
.exec-card.tone-risk .exec-tag{{background:#fee2e2;color:#b91c1c;}}
.exec-title{{font-size:13px;color:var(--ink);}}.exec-body{{font-size:12px;color:var(--ink);line-height:1.62;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:13px 15px;}}
.kpi .label{{font-size:12px;color:var(--muted);font-weight:600;}}
.kpi .val{{font-size:21px;font-weight:800;color:var(--navy);margin:4px 0;font-variant-numeric:tabular-nums;}}
body.theme-dark .kpi .val{{color:var(--accent);}}
.kpi .hint{{font-size:11.5px;color:var(--muted);line-height:1.45;}}
.chart-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;}}
@media (max-width:920px){{.chart-grid{{grid-template-columns:1fr;}}}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:11px;padding:16px 18px;scroll-margin-top:56px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14.5px;margin-bottom:8px;border-bottom:2px solid var(--border);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center;gap:8px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-sub{{font-size:11.5px;color:var(--muted);margin:-2px 0 8px;}}
.chart-canvas{{width:100%;height:305px;}}
.card-head-row{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar input[type="search"],.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:12.5px;}}
.filter-bar input[type="search"]{{min-width:240px;}}
.cnt-pill{{font-size:11.5px;color:var(--muted);margin-left:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;font-weight:600;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
tbody tr:nth-child(even){{background:rgba(148,163,184,.05);}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.pill-ok{{display:inline-block;padding:2px 8px;border-radius:999px;background:#dcfce7;color:#166534;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-warn{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fef3c7;color:#92400e;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-risk{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fee2e2;color:#b91c1c;font-size:11px;font-weight:700;white-space:nowrap;}}
.row-extra{{display:none;}}tr.row-extra[data-expanded="1"],tr.row-extra[data-open="1"]{{display:table-row;}}
.num-col{{text-align:right;font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap;}}
{visuals_css}
@media print{{
  body{{background:#fff !important;color:#0f172a !important;}}
  .actions,.filter-bar,.btn-mini,.bv-quicknav{{display:none !important;}}
  tr.row-extra{{display:table-row !important;}}
  .wrap{{max-width:none;padding:0;gap:12px;}}
  .card,.chart-card,.exec-strip{{break-inside:avoid;box-shadow:none !important;}}
  .chart-grid{{grid-template-columns:repeat(2,minmax(0,1fr)) !important;gap:10px !important;}}
  .chart-frame{{height:245px !important;}}
}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <div class="topbar-title-row">
      <h1>{_esc(subject_name)} · {_esc(title)}</h1>
      <span class="hero-pill">{_esc(hero_pill)}</span>
    </div>
    <div class="sub">{_esc(hero_sub)}</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn btn-primary" onclick="window.print()">打印 / 导出 PDF</button>
  </div>
</header>
{nav_html}
<main class="wrap">
{body_html}
</main>
<script>{vendor_js}</script>
<script>{_INTERACTIVE_JS}</script>
</body>
</html>"""
    if 'class="chart-canvas"' in doc:
        return embed_static_charts(doc, vendor_path)
    return doc


# --------------------------------------------------------------------------- #
# 1. HTML Renderers (compare & market)
# --------------------------------------------------------------------------- #

_COMPARE_CHART_COPY = {
    "yearly_line": ("多竞品年度中标走势对比", "公开中标年度统计，编制当年按已披露进度"),
    "amount_bar": ("单项目金额档位占比对比（%）", "仅列已披露档位"),
    "province_bar": ("重点省份中标频次对标 TOP 10", "按各对标企业已披露次数合计排序"),
    "radar": ("五维竞争力相对雷达图", "每个维度以对标组最高值为基准"),
}


def _compare_count(value: Any) -> str:
    return f"{value:,}" if value is not None else "-"


def _compare_percent(value: Any) -> str:
    return f"约 {value:.2f}%" if value is not None else "-"


def _compare_year(year: str, model: Mapping[str, Any]) -> str:
    return f"{year}（已披露）" if str(model.get("as_of_year")) == year else year


def render_compare_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("competitor_compare") or {}
    comps: List[Dict[str, Any]] = list(m.get("competitors") or [])
    overlaps: List[Dict[str, Any]] = list(m.get("overlapping_buyers") or [])
    exclusives: List[Dict[str, Any]] = list(m.get("exclusive_buyers") or [])
    ledger: List[Dict[str, Any]] = list(m.get("recent_ledger") or [])
    kpis = m.get("kpis") or {}
    charts = m.get("charts") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    sname = str(m.get("subject_name") or (payload.get("subject") or {}).get("enterprise") or "竞品对标")

    sec = 0

    def _sh(title: str, sub: str = "", badge: str = "") -> str:
        nonlocal sec
        sec += 1
        return render_section_header_html(f"{sec:02d}", title, sub, badge)

    blocks: List[str] = []
    # Top Executive Strip
    blocks.append(_exec_strip_html(m.get("executive_highlights") or [], gen_date, "核心竞争研判摘要"))

    # 01 Caliber Bento
    cf = m.get("caliber_formal") or {}
    blocks.append(
        '<section class="card" id="sec-caliber">'
        + _sh("口径与边界", "明确对标主体范围、全量统计与近期样本分层口径及使用提示", "数据范围 · 参考依据 · 注意事项")
        + render_caliber_bento_html(cf)
        + '</section>'
    )

    # 02 Data Issues & Hygiene
    blocks.append(
        '<section class="card" id="sec-hygiene">'
        + _sh("数据问题发现以及处理方式", "披露代理机构剥离、跨平台去重与主体全称归一化处理明细", "透明披露 · 终端提纯")
        + render_data_issues_html(m.get("data_hygiene") or {})
        + '</section>'
    )

    # 03 KPI Strip + Comprehensive Peer Matrix + 4 Charts
    kpi_html = (
        '<div class="kpi-grid">'
        f'<div class="kpi"><div class="label">参与对标竞品</div><div class="val">{kpis.get("competitor_count", len(comps))} 家</div><div class="hint">{" ｜ ".join(c["short_name"] for c in comps)}</div></div>'
        f'<div class="kpi"><div class="label">已列历史年度中标合计</div><div class="val">{_compare_count(kpis.get("combined_hist_wins"))} 次</div><div class="hint">按各对标企业已列年度统计汇总</div></div>'
        f'<div class="kpi"><div class="label">确认中标样本 / 去重终端甲方</div><div class="val">{kpis.get("total_sample_wins", 0)} 条 / {kpis.get("unique_buyers_total", 0)} 家</div><div class="hint">已过滤 {kpis.get("agency_filtered", 0)} 次招标代理机构干扰</div></div>'
        f'<div class="kpi"><div class="label">重合终端甲方</div><div class="val">{len(overlaps)} 家</div><div class="hint">观察到多家对标企业分别中标的甲方</div></div>'
        '</div>'
    )
    years = list(m.get("shared_years") or [])[-2:]
    comp_tr = "".join(
        f'<tr><td><strong>{_esc(c["name"])}</strong></td>'
        f'<td class="num-col">{_compare_count(c["hist_total_wins"])}</td>'
        f'<td class="num-col">{" / ".join(_compare_count(c["trend_map"].get(y)) for y in years) or "-"}</td>'
        f'<td>{_esc(c["yoy_label"])}</td>'
        f'<td class="num-col">{_compare_percent(c["large_100w_pct"])}</td>'
        f'<td class="num-col">{_compare_count(c["province_count"] if c["province_map"] else None)}</td>'
        f'<td>{_esc(c["top_provinces_display"])}</td>'
        f'<td>{_esc(c["top_subjects_display"])}</td></tr>'
        for c in comps
    )
    chart_cards = "".join(_chart_card_html(*_COMPARE_CHART_COPY[key], spec) for key, spec in charts.items())
    year_label = " / ".join(_compare_year(y, m) for y in years) or "已列年度"
    charts_html = f'<div class="chart-grid" style="margin-top:14px;">{chart_cards}</div>' if chart_cards else ""
    blocks.append(
        '<section class="card" id="sec-matrix">'
        + _sh("竞品全景实力与四维可视化对标", "从历史体量、增长动能、金额带结构与区域格局多维横向对照", "全量统计 · 横向对标")
        + kpi_html
        + '<div class="card-head-row" style="margin-top:14px;"><div class="panel-title" style="margin:0;border:0;padding:0;"><span>竞品综合指标对照表</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'cmpMatrixTable\',\'竞品综合对照_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + f'<table id="cmpMatrixTable"><thead><tr><th>对标企业</th><th>历史累计中标</th><th>{year_label}</th><th>年度同比</th><th>百万级大单占比(推算)</th><th>覆盖省数</th><th>主力省份</th><th>核心中标标的</th></tr></thead>'
        + f'<tbody>{comp_tr}</tbody></table>'
        + charts_html
        + '</section>'
    )

    # 04 Overlapping Buyers & Exclusive Poaching Strongholds
    ov_tr = "".join(
        f'<tr><td><strong>{_esc(o["buyer"])}</strong></td>'
        f'<td>{_esc(o["region"])}</td>'
        f'<td><span class="pill-warn">{_esc(o["breakdown_display"])}</span></td>'
        f'<td class="num-col">{o["total_wins"]}</td>'
        f'<td style="white-space:nowrap;">{_esc(o["latest_date"])}</td>'
        f'<td>{_esc(o["subjects"])}</td></tr>'
        for o in overlaps
    ) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">当前近期样本中暂未发现多方共同中标的终端甲方（各方终端客群呈错位分布）。</td></tr>'

    ex_limit = 20
    ex_tr_parts: List[str] = []
    for idx, e in enumerate(exclusives):
        ec = ' class="row-extra"' if idx >= ex_limit else ""
        ex_tr_parts.append(
            f'<tr{ec}><td><span class="badge">{_esc(e["owner"])}</span></td>'
            f'<td><strong>{_esc(e["buyer"])}</strong></td>'
            f'<td>{_esc(e["region"])}</td>'
            f'<td class="num-col">{e["win_count"]}</td>'
            f'<td class="num-col">{_esc(e["amount_display"])}</td>'
            f'<td style="white-space:nowrap;">{_esc(e["latest_date"])}</td>'
            f'<td>{_esc(e["subjects"])}</td></tr>'
        )
    ex_tr = "".join(ex_tr_parts) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">当前无样本单方中标甲方记录。</td></tr>'
    ex_opts = "".join(f'<option value="{_esc(c["short_name"])}">仅看 {_esc(c["short_name"])} 样本单方中标客户</option>' for c in comps)
    ex_btn = (
        f'<button class="btn-mini" data-open="0" data-total="{len(exclusives)}" data-limit="{ex_limit}" '
        f'onclick="toggleFoldRows(\'exclBody\',this)">展开全部 {len(exclusives)} 条</button>'
        if len(exclusives) > ex_limit else ""
    )
    blocks.append(
        '<section class="card" id="sec-buyers">'
        + _sh("重合与样本单方中标甲方", "确认中标样本按终端采购单位归并", "终端采购单位")
        + '<div class="card-head-row"><div class="panel-title" style="margin:0;border:0;padding:0;">'
        + f'<span>正面重合终端甲方清单（共 {len(overlaps)} 家）</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'ovTable\',\'重合终端甲方_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + '<table id="ovTable"><thead><tr><th>终端采购单位（重合甲方）</th><th>地区</th><th>各方中标次数对照</th><th>合计频次</th><th>最近中标</th><th>代表中标标的</th></tr></thead>'
        + f'<tbody>{ov_tr}</tbody></table>'
        + '<div class="card-head-row" style="margin-top:18px;"><div class="panel-title" style="margin:0;border:0;padding:0;">'
        + f'<span>样本单方中标终端甲方（Top {len(exclusives)}）</span></div>'
        + f'<div style="display:flex;gap:6px;">{ex_btn}<button class="btn-mini" onclick="exportScenarioCsv(\'exclTable\',\'样本单方中标甲方_{_esc(sname)}.csv\')">导出 CSV</button></div></div>'
        + '<div class="filter-bar">'
        + '<input id="exclFilter" type="search" placeholder="筛选甲方名称、省份或标的..." oninput="filterTableRows(\'exclFilter\',\'exclBody\',\'exclOwnerSel\',0)">'
        + f'<select id="exclOwnerSel" onchange="filterTableRows(\'exclFilter\',\'exclBody\',\'exclOwnerSel\',0)"><option value="">全部归属竞品</option>{ex_opts}</select>'
        + f'<span class="cnt-pill" id="exclBody_cnt">当前显示 {min(len(exclusives), ex_limit)} 条</span></div>'
        + '<table id="exclTable"><thead><tr><th>当前主导竞品</th><th>终端采购单位</th><th>地区</th><th>近期中标次数</th><th>已披露金额</th><th>最近中标</th><th>核心中标标的</th></tr></thead>'
        + f'<tbody id="exclBody">{ex_tr}</tbody></table>'
        + '</section>'
    )

    # 05 Recent Win Ledger (collapsible + filterable + CSV)
    led_limit = 20
    led_tr_parts: List[str] = []
    for idx, r in enumerate(ledger):
        ec = ' class="row-extra"' if idx >= led_limit else ""
        led_tr_parts.append(
            f'<tr{ec}><td><span class="badge">{_esc(r["competitor"])}</span></td>'
            f'<td style="white-space:nowrap;">{_esc(r["publish_date"])}</td>'
            f'<td><span class="{"pill-ok" if r["role"] == "中标" else "pill-warn"}">{_esc(r["role"])}</span></td>'
            f'<td><strong>{_esc(r["title"])}</strong><div style="font-size:11px;color:var(--muted);">标的：{_esc(r["subject"])}</div></td>'
            f'<td>{_esc(r["buyer"])}</td>'
            f'<td>{_esc(r["region"])}</td>'
            f'<td class="num-col">{_esc(r["amount_display"])}</td></tr>'
        )
    led_tr = "".join(led_tr_parts) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">暂无中标明细记录。</td></tr>'
    led_opts = "".join(f'<option value="{_esc(c["short_name"])}">仅看 {_esc(c["short_name"])}</option>' for c in comps)
    led_btn = (
        f'<button class="btn-mini" data-open="0" data-total="{len(ledger)}" data-limit="{led_limit}" '
        f'onclick="toggleFoldRows(\'ledBody\',this)">展开全部 {len(ledger)} 条</button>'
        if len(ledger) > led_limit else ""
    )
    blocks.append(
        '<section class="card" id="sec-ledger">'
        + _sh("近期中标明细对标台账", "支持按竞品、甲方名称、地区与标的关键词实时检索与 CSV 导出", f"共 {len(ledger)} 条明细")
        + '<div class="card-head-row"><div></div>'
        + f'<div style="display:flex;gap:6px;">{led_btn}<button class="btn-mini" onclick="exportScenarioCsv(\'ledTable\',\'竞品近期中标明细_{_esc(sname)}.csv\')">导出 CSV</button></div></div>'
        + '<div class="filter-bar">'
        + '<input id="ledFilter" type="search" placeholder="筛选公告标题、终端甲方、省份或标的..." oninput="filterTableRows(\'ledFilter\',\'ledBody\',\'ledCompSel\',0)">'
        + f'<select id="ledCompSel" onchange="filterTableRows(\'ledFilter\',\'ledBody\',\'ledCompSel\',0)"><option value="">全部竞品</option>{led_opts}</select>'
        + f'<span class="cnt-pill" id="ledBody_cnt">当前显示 {min(len(ledger), led_limit)} 条</span></div>'
        + '<table id="ledTable"><thead><tr><th>竞品</th><th>发布日期</th><th>角色</th><th>公告标题与标的</th><th>采购方</th><th>省份</th><th>披露金额</th></tr></thead>'
        + f'<tbody id="ledBody">{led_tr}</tbody></table>'
        + '</section>'
    )

    # 06 Glossary
    blocks.append(
        '<section class="card" id="sec-glossary">'
        + _sh("指标口径与专业术语注释", "便于业务、售前与管理层快速对齐口径定义", "术语注释")
        + _render_scenario_glossary_html(_SCENARIO_GLOSSARY["compare"])
        + '</section>'
    )

    nav_links = [
        ("#sec-exec", "核心研判"),
        ("#sec-caliber", "口径与边界"),
        ("#sec-hygiene", "数据清洗"),
        ("#sec-matrix", "全景与图表"),
        ("#sec-buyers", "重合与单方中标"),
        ("#sec-ledger", "中标明细"),
        ("#sec-glossary", "术语注释"),
    ]
    return _scenario_html_shell(
        title="竞品中标横向对标看板",
        subject_name=sname,
        hero_sub=f"生成时间：{gen_date} ｜ 数据模式：{'样例演练' if ds.get('dry_run') else '真实数据'} ｜ 对标主体：{'、'.join(m.get('full_names') or [])}",
        hero_pill="多竞品中标对标",
        nav_links=nav_links,
        body_html="\n".join(blocks),
    )


def render_market_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("market_landscape") or {}
    kw = str(m.get("keyword") or (payload.get("subject") or {}).get("enterprise") or "招投标行业")
    kpis = m.get("kpis") or {}
    charts = m.get("charts") or {}
    winners: List[Dict[str, Any]] = list(m.get("top_winners") or [])
    buyers: List[Dict[str, Any]] = list(m.get("top_buyers") or [])
    agents: List[Dict[str, Any]] = list(m.get("top_agents") or [])
    notices: List[Dict[str, Any]] = list(m.get("notice_rows") or [])
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"

    sec = 0

    def _sh(title: str, sub: str = "", badge: str = "") -> str:
        nonlocal sec
        sec += 1
        return render_section_header_html(f"{sec:02d}", title, sub, badge)

    blocks: List[str] = []
    blocks.append(_exec_strip_html(m.get("executive_highlights") or [], gen_date, "行业景气与格局核心研判"))

    # 01 Caliber
    blocks.append(
        '<section class="card" id="sec-caliber">'
        + _sh("口径与边界", "明确行业关键词、12个月月度景气切片与近期样本统计边界", "数据范围 · 参考依据 · 注意事项")
        + render_caliber_bento_html(m.get("caliber_formal") or {})
        + '</section>'
    )

    # 02 Data Issues
    blocks.append(
        '<section class="card" id="sec-hygiene">'
        + _sh("数据问题发现以及处理方式", "披露检索去重、四档金额区间统计、重点中标额详情补齐及甲方归类方法", "透明披露 · 金额补齐")
        + render_data_issues_html(m.get("data_hygiene") or {})
        + '</section>'
    )

    # 03 KPI Strip + 4 Charts
    hg = kpis.get("half_growth_pct")
    monthly_value, monthly_hint = market_monthly_count_copy(kpis)
    hg_hint = f"近6月较前6月 {hg:+.2f}% · 峰值 {kpis.get('peak_month', '-')}" if hg is not None else monthly_hint
    kpi_html = (
        '<div class="kpi-grid">'
        f'<div class="kpi"><div class="label">近12个月公开标讯总量</div><div class="val">{_esc(monthly_value)}</div><div class="hint">{_esc(hg_hint)}</div></div>'
        f'<div class="kpi"><div class="label">有效近期样本 / 含中标公告</div><div class="val">{kpis.get("sample_clean_count", 0)} / {kpis.get("win_notice_count", 0)} 条</div><div class="hint">详情补齐真实中标额 {kpis.get("detail_enriched_count", 0)} 条</div></div>'
        f'<div class="kpi"><div class="label">中标企业与集中度</div><div class="val">{kpis.get("unique_winners", 0)} 家</div><div class="hint">样本 CR3 约 {kpis.get("cr3_pct", 0):.2f}% / CR5 约 {kpis.get("cr5_pct", 0):.2f}%</div></div>'
        f'<div class="kpi"><div class="label">500万以上中大型项目占比</div><div class="val">约 {kpis.get("large_500w_pct", 0):.2f}%</div><div class="hint">已披露中标额合计 {_esc(kpis.get("disclosed_amt_display", "-"))}</div></div>'
        '</div>'
    )
    charts_html = (
        '<div class="chart-grid" style="margin-top:14px;">'
        + _chart_card_html(f"{kw}近12个月招采景气度走势", "按自然月逐月统计公开标讯总量", charts.get("monthly_line") or {})
        + _chart_card_html("采购甲方机构类型结构分布", "优先采信原生机构标签并按规范词典补全", charts.get("sector_pie") or {})
        + _chart_card_html("全市场四档金额区间分布", "按四档金额门槛分别统计近12个月项目数", charts.get("amount_bar") or {})
        + _chart_card_html("招采区域热度分布 TOP 10", "基于近期有效样本按省份聚合", charts.get("region_hbar") or {})
        + '</div>'
    )
    blocks.append(
        '<section class="card" id="sec-charts">'
        + _sh("行业景气度、价格带与区域结构", "全市场月度走势与价格带叠加近期样本甲方/区域画像", "12月景气 · 价格带")
        + kpi_html
        + charts_html
        + '</section>'
    )

    # 04 Winning Players & Active Buyers
    w_tr = "".join(
        f'<tr><td>{i}</td><td><strong>{_esc(w["winner"])}</strong></td>'
        f'<td class="num-col">{w["win_count"]}</td>'
        f'<td><span class="badge">{_esc(w["share_display"])}</span></td>'
        f'<td class="num-col">{_esc(w["amount_display"])}</td>'
        f'<td>{_esc(w["regions"])}</td>'
        f'<td style="white-space:nowrap;">{_esc(w["latest_date"])}</td>'
        f'<td>{_esc(w["subjects"])}</td></tr>'
        for i, w in enumerate(winners, start=1)
    ) or '<tr class="empty-row"><td colspan="8" style="color:var(--muted);">当前样本暂未提取到具名中标企业。</td></tr>'

    b_tr = "".join(
        f'<tr><td>{i}</td><td><strong>{_esc(b["buyer"])}</strong></td>'
        f'<td><span class="badge">{_esc(b["sector"])}</span></td>'
        f'<td>{_esc(b["region"])}</td>'
        f'<td class="num-col">{b["count"]}</td>'
        f'<td class="num-col">{_esc(b["amount_display"])}</td>'
        f'<td style="white-space:nowrap;">{_esc(b["latest_date"])}</td></tr>'
        for i, b in enumerate(buyers, start=1)
    ) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">暂无活跃甲方聚合记录。</td></tr>'

    ag_chips = "".join(f'<span class="badge" style="margin:2px 4px 2px 0;">{_esc(a["agent"])} ({a["count"]}次)</span>' for a in agents)
    ag_strip = f'<div style="margin-top:12px;padding:10px 12px;background:var(--bg);border:1px solid var(--border);border-radius:8px;font-size:12px;"><strong>活跃招标代理机构 Top {len(agents)}：</strong>{ag_chips}</div>' if agents else ""

    blocks.append(
        '<section class="card" id="sec-players">'
        + _sh("中标企业与采购方", "按列明中标企业的结果公告统计中标次数。采购方统计剔除代理机构。", f"CR3 约 {kpis.get('cr3_pct', 0):.2f}%")
        + '<div class="card-head-row"><div class="panel-title" style="margin:0;border:0;padding:0;">'
        + f'<span>样本中标企业排行（前 {len(winners)} 家）</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'winRankTable\',\'主要中标企业_{_esc(kw)}.csv\')">导出 CSV</button></div>'
        + '<table id="winRankTable"><thead><tr><th>#</th><th>中标企业</th><th>中标次数</th><th>样本份额(推算)</th><th>已披露中标额</th><th>活跃省份</th><th>最近中标</th><th>代表标的</th></tr></thead>'
        + f'<tbody>{w_tr}</tbody></table>'
        + '<div class="card-head-row" style="margin-top:18px;"><div class="panel-title" style="margin:0;border:0;padding:0;">'
        + f'<span>活跃终端采购甲方排行（Top {len(buyers)}）</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'buyerRankTable\',\'行业活跃甲方_{_esc(kw)}.csv\')">导出 CSV</button></div>'
        + '<table id="buyerRankTable"><thead><tr><th>#</th><th>采购甲方</th><th>机构类型</th><th>所在省份</th><th>发布公告数</th><th>披露金额</th><th>最近发布</th></tr></thead>'
        + f'<tbody>{b_tr}</tbody></table>'
        + ag_strip
        + '</section>'
    )

    # 05 Notice Ledger (collapsible + filterable + CSV)
    n_limit = 20
    n_tr_parts: List[str] = []
    info_types = sorted({r["info_type"] for r in notices if r.get("info_type")})
    for idx, r in enumerate(notices):
        ec = ' class="row-extra"' if idx >= n_limit else ""
        t_cls = "pill-ok" if "中标" in r["info_type"] else ("pill-warn" if "招标" in r["info_type"] else "badge")
        n_tr_parts.append(
            f'<tr{ec}><td style="white-space:nowrap;">{_esc(r["publish_date"])}</td>'
            f'<td><span class="{t_cls}">{_esc(r["info_type"])}</span></td>'
            f'<td><strong>{_esc(r["title"])}</strong><div style="font-size:11px;color:var(--muted);">类型：{_esc(r["project_type"])} ｜ 标的：{_esc(r["subject"])}</div></td>'
            f'<td>{_esc(r["buyer"])}<div style="font-size:11px;color:var(--muted);">{_esc(r["sector"])} · {_esc(r["region"])}</div></td>'
            f'<td>{_esc(r["winner"])}</td>'
            f'<td class="num-col">{_esc(r["amount_display"])}</td></tr>'
        )
    n_tr = "".join(n_tr_parts) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">暂无标讯明细记录。</td></tr>'
    it_opts = "".join(f'<option value="{_esc(t)}">仅看 {_esc(t)}</option>' for t in info_types)
    n_btn = (
        f'<button class="btn-mini" data-open="0" data-total="{len(notices)}" data-limit="{n_limit}" '
        f'onclick="toggleFoldRows(\'mktNoticeBody\',this)">展开全部 {len(notices)} 条</button>'
        if len(notices) > n_limit else ""
    )
    blocks.append(
        '<section class="card" id="sec-notices">'
        + _sh("细分行业标讯与已补齐金额明细台账", "支持按公告类型、采购甲方、中标方与省份实时筛选与 CSV 导出", f"共 {len(notices)} 条有效标讯")
        + '<div class="card-head-row"><div></div>'
        + f'<div style="display:flex;gap:6px;">{n_btn}<button class="btn-mini" onclick="exportScenarioCsv(\'mktNoticeTable\',\'行业标讯明细_{_esc(kw)}.csv\')">导出 CSV</button></div></div>'
        + '<div class="filter-bar">'
        + '<input id="mktFilter" type="search" placeholder="筛选项目标题、采购甲方、中标企业或省份..." oninput="filterTableRows(\'mktFilter\',\'mktNoticeBody\',\'mktTypeSel\',1)">'
        + f'<select id="mktTypeSel" onchange="filterTableRows(\'mktFilter\',\'mktNoticeBody\',\'mktTypeSel\',1)"><option value="">全部公告类型</option>{it_opts}</select>'
        + f'<span class="cnt-pill" id="mktNoticeBody_cnt">当前显示 {min(len(notices), n_limit)} 条</span></div>'
        + '<table id="mktNoticeTable"><thead><tr><th>发布日期</th><th>公告类型</th><th>公告标题与标的</th><th>采购甲方与地区</th><th>中标企业</th><th>披露金额</th></tr></thead>'
        + f'<tbody id="mktNoticeBody">{n_tr}</tbody></table>'
        + '</section>'
    )

    # 06 Glossary
    blocks.append(
        '<section class="card" id="sec-glossary">'
        + _sh("指标口径与专业术语注释", "便于投研、市场与售前团队对齐指标定义", "术语注释")
        + _render_scenario_glossary_html([
            (term.replace("中标玩家", "中标企业"), definition)
            for term, definition in _SCENARIO_GLOSSARY["market"]
        ])
        + '</section>'
    )

    nav_links = [
        ("#sec-exec", "核心研判"),
        ("#sec-caliber", "口径与边界"),
        ("#sec-hygiene", "数据清洗"),
        ("#sec-charts", "景气与价格带"),
        ("#sec-players", "中标企业与采购方"),
        ("#sec-notices", "标讯台账"),
        ("#sec-glossary", "术语注释"),
    ]
    return _scenario_html_shell(
        title="细分行业市场格局看板",
        subject_name=kw,
        hero_sub=f"生成时间：{gen_date} ｜ 数据模式：{'样例演练' if ds.get('dry_run') else '真实数据'} ｜ 覆盖范围：{m.get('region_label', '全国')} ｜ 12个月按月切片",
        hero_pill="细分行业市场格局",
        nav_links=nav_links,
        body_html="\n".join(blocks),
    )


# --------------------------------------------------------------------------- #
# 2. Excel Workbook Renderers (compare & market)
# --------------------------------------------------------------------------- #

def _auto_fit_sheet(ws, widths: Optional[Dict[int, int]] = None) -> None:
    widths = widths or {}
    for col_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col_idx)
        if col_idx in widths:
            ws.column_dimensions[col_letter].width = widths[col_idx]
            continue
        best = 12
        for row_idx in range(1, min(ws.max_row, 80) + 1):
            v = ws.cell(row=row_idx, column=col_idx).value
            if v is not None:
                best = max(best, min(46, len(str(v)) * 1.4 + 4))
        ws.column_dimensions[col_letter].width = best


def _bidding_scenario_excel_copy(value: Any) -> str:
    text = sanitize_scope_copy(value)
    for old, new in (
        ("行业景气度走势", "月度公告数量"),
        ("甲方结构与项目形态", "采购单位及项目类型"),
        ("价格带与大额门槛", "项目金额区间"),
        ("竞争格局与中标玩家", "中标次数分布"),
        ("，需求释放节奏清晰", ""),
        ("补充穿透真实中标额", "查阅原公告补录金额"),
        ("已穿透详情提取真实中标金额", "已按原公告补录中标金额"),
        ("中标玩家", "中标企业"),
        ("竞争玩家格局", "中标企业分布"),
        ("区域热度", "地区公告数"),
        ("月度景气曲线", "月度公告数"),
        ("近期分页采集并去重后的", "近期去重后的"),
        ("历史统计采用已返回年度和维度", "历史统计采用公开资料所列年份和项目"),
        ("各维度最高值", "各项最高值"),
        ("未保留至台账", "未列入台账"),
        ("原采集样本", "原始查询记录"),
        ("按月时间切片总量统计", "按月统计公告总量"),
        ("详情补齐金额", "从原公告补录金额"),
        ("金额补齐口径", "公告金额处理"),
        ("统计口径分层：", ""),
        ("代表近期活跃竞争态势", "用于比较近期公告情况"),
        ("头部包括 ", "中标次数较多的有"),
        ("全量历史中标统计", "公开历史中标统计"),
        ("公开招投标中标聚合统计", "公开中标统计"),
        ("，用于衡量长期中标基本盘", ""),
        ("自动剔除招标代理机构与项目管理公司后", "排除招标代理机构与项目管理公司后"),
        ("真实终端采购单位", "终端采购单位"),
        ("五维竞争力雷达（相对得分）", "同组相对得分"),
        ("进行相对归一化计算的综合对照视图，反映同行间相对强弱而非绝对行业排名", "作为计算同组相对得分的基准"),
        ("招标代理机构过滤", "招标代理机构的处理"),
        ("通过规范词典自动剥离代理机构", "排除识别出的代理机构"),
        ("12个月月度景气切片", "近 12 个月公告数"),
        ("构成的景气度曲线，用于识别季节性采购高峰与半年期需求扩张/回落趋势", "，可比较各月公告数"),
        ("还原行业价格带结构", "估算各金额区间的公告占比"),
        ("重点中标额详情补齐", "补录公告金额"),
        ("逐条穿透公告详情页，提取真实中标金额与细化标的物，弥补检索列表页未直接返回金额的局限", "查阅原公告，补录公开披露的中标金额和标的"),
        ("自动剔除不同招采网站同步转载的重复公告与同项目多阶段冗余条目", "同一公告的跨站转载及同一项目的重复记录只计一次"),
        ("标杆玩家", "主要中标企业"),
    ):
        text = text.replace(old, new)
    return text


def _append_caliber_hygiene_glossary_sheet(
    wb: Workbook,
    *,
    subject_name: str,
    caliber_formal: Mapping[str, Any],
    hygiene: Mapping[str, Any],
    glossary: Sequence[Tuple[str, str]],
) -> None:
    ws = wb.create_sheet("分页覆盖与数据口径")
    ws["A1"] = f"{subject_name} · 数据范围与统计说明"
    ws["A1"].font = TITLE_FONT
    ws.merge_cells("A1:D1")
    ws.row_dimensions[1].height = 28

    _style_header(ws, 3, ["口径项目", "详细说明"], fill=NAVY_FILL)
    cur = _write_rows(ws, 4, [
        ["数据范围", _bidding_scenario_excel_copy(caliber_formal.get("data_scope") or "-")],
        ["参考依据", _bidding_scenario_excel_copy(caliber_formal.get("reference_basis") or "-")],
        ["需要注意的点", _bidding_scenario_excel_copy(caliber_formal.get("attention_text") or "-")],
    ])
    cur += 1
    ws.cell(row=cur, column=1, value="指标口径与专业术语注释").font = BOLD_FONT
    cur += 1
    _style_header(ws, cur, ["术语或指标", "说明"], fill=NAVY_FILL)
    _write_rows(ws, cur + 1, [[_bidding_scenario_excel_copy(t), _bidding_scenario_excel_copy(d)] for t, d in glossary])
    _auto_fit_sheet(ws, {1: 24, 2: 52, 3: 52, 4: 20})


def build_compare_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    m = core.get("competitor_compare") or {}
    comps = list(m.get("competitors") or [])
    overlaps = list(m.get("overlapping_buyers") or [])
    exclusives = list(m.get("exclusive_buyers") or [])
    ledger = list(m.get("recent_ledger") or [])
    sname = str(m.get("subject_name") or "竞品对标")

    wb = Workbook()
    # Sheet 1: 同类企业中标对比
    ws1 = wb.active
    ws1.title = "同类企业中标对比"
    ws1["A1"] = f"{sname} · 同类企业中标对比"
    ws1["A1"].font = TITLE_FONT
    ws1.merge_cells("A1:H1")
    ws1.row_dimensions[1].height = 28
    years = list(m.get("shared_years") or [])[-2:]
    _style_header(ws1, 3, ["对标企业", "历史累计中标", *[_compare_year(y, m) for y in years],
                           "年度同比", "百万级大单占比(推算)", "覆盖省数", "核心中标标的"])
    cur = _write_rows(ws1, 4, [
        [c["name"], c["hist_total_wins"], *[c["trend_map"].get(y) for y in years], c["yoy_label"],
         _compare_percent(c["large_100w_pct"]), c["province_count"] if c["province_map"] else None,
         c["top_subjects_display"]] for c in comps
    ], num_cols={2, 5 + len(years), *range(3, 3 + len(years))})
    cur += 1
    _style_header(ws1, cur, ["比较项目", "主要差异", "依据与建议"], fill=SUB_FILL)
    _write_rows(ws1, cur + 1, [[_bidding_scenario_excel_copy(x.get("tag", "-")), _bidding_scenario_excel_copy(x.get("title", "-")), _bidding_scenario_excel_copy(x.get("body", "-"))] for x in (m.get("executive_highlights") or [])])
    _auto_fit_sheet(ws1, {1: 30, 2: 22, 3: 54, 4: 14, 5: 22, 6: 18, 7: 12, 8: 40})

    # Sheet 2: 年度中标、金额及地区对比
    ws2 = wb.create_sheet("年度中标、金额及地区")
    ws2["A1"] = "同类企业历年中标次数"
    ws2["A1"].font = TITLE_FONT
    yrs = list(m.get("shared_years") or [])
    _style_header(ws2, 3, ["年度"] + [c["short_name"] for c in comps])
    y_rows = [[_compare_year(y, m)] + [c["trend_map"].get(y) for c in comps] for y in yrs]
    cur2 = _write_rows(ws2, 4, y_rows, num_cols=set(range(2, 2 + len(comps))))
    cur2 += 1
    ws2.cell(row=cur2, column=1, value="单项目金额档位占比（%）").font = BOLD_FONT
    cur2 += 1
    _style_header(ws2, cur2, ["金额档位"] + [f"{c['short_name']}占比(%)" for c in comps], fill=SUB_FILL)
    b_rows = [[b] + [c.get("amount_bracket_display", {}).get(b, "-") for c in comps] for b in ("10万以下", "10万~50万", "50万~100万", "100万~500万", "500万及以上")]
    cur2 = _write_rows(ws2, cur2 + 1, b_rows, num_cols=set(range(2, 2 + len(comps))))
    cur2 += 1
    ws2.cell(row=cur2, column=1, value="中标次数前十的省份").font = BOLD_FONT
    cur2 += 1
    _style_header(ws2, cur2, ["省份"] + [c["short_name"] for c in comps], fill=NAVY_FILL)
    p_rows = [[p] + [c["province_map"].get(p, 0) if c["province_map"] else None for c in comps] for p in (m.get("top10_provinces") or [])]
    _write_rows(ws2, cur2 + 1, p_rows, num_cols=set(range(2, 2 + len(comps))))
    _auto_fit_sheet(ws2)

    # Sheet 3: 重合甲方与独占挖角清单
    ws3 = wb.create_sheet("重合及单方中标甲方")
    ws3["A1"] = f"多家企业中标的终端采购单位（共 {len(overlaps)} 家 · 已剔除招标代理机构）"
    ws3["A1"].font = TITLE_FONT
    _style_header(ws3, 3, ["终端采购单位", "所在省份", "各方中标次数对照", "合计频次", "最近中标", "代表中标标的"])
    cur3 = _write_rows(
        ws3, 4,
        [[o["buyer"], o["region"], o["breakdown_display"], o["total_wins"], o["latest_date"], o["subjects"]] for o in overlaps] or [["-", "-", "本次公告样本无重合的终端采购单位", 0, "-", "-"]],
        num_cols={4},
    )
    cur3 += 1
    ws3.cell(row=cur3, column=1, value=f"样本中仅见一家企业中标的采购单位（展示 {len(exclusives)} 家）").font = BOLD_FONT
    cur3 += 1
    _style_header(ws3, cur3, ["中标企业", "终端采购单位", "省份", "近期中标次数", "披露金额", "最近中标", "核心标的"], fill=SUB_FILL)
    _write_rows(
        ws3, cur3 + 1,
        [[e["owner"], e["buyer"], e["region"], e["win_count"], e["amount_display"], e["latest_date"], e["subjects"]] for e in exclusives],
        num_cols={4},
    )
    _auto_fit_sheet(ws3, {1: 28, 2: 34, 3: 24, 4: 14, 5: 16, 6: 14, 7: 38})

    # Sheet 4: 中标与候选公告明细
    ws4 = wb.create_sheet("中标与候选公告明细")
    _style_header(ws4, 1, ["竞品", "发布日期", "角色", "公告标题", "采购方", "省份", "公告披露金额", "标的物"])
    _write_rows(ws4, 2, [[r["competitor"], r["publish_date"], r["role"], r["title"], r["buyer"], r["region"], r["amount_display"], r["subject"]] for r in ledger])
    _auto_fit_sheet(ws4, {1: 14, 2: 14, 3: 10, 4: 48, 5: 30, 6: 12, 7: 16, 8: 32})

    # Sheet 5: 分页覆盖与数据口径
    _append_caliber_hygiene_glossary_sheet(
        wb,
        subject_name=sname,
        caliber_formal=m.get("caliber_formal") or {},
        hygiene=m.get("data_hygiene") or {},
        glossary=_SCENARIO_GLOSSARY["compare"],
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


def build_market_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    m = core.get("market_landscape") or {}
    kw = str(m.get("keyword") or "招投标行业")

    wb = Workbook()
    # Sheet 1: 行业公告与中标总览
    ws1 = wb.active
    ws1.title = "行业公告与中标总览"
    ws1["A1"] = f"{kw} · 招标采购公告与中标分布"
    ws1["A1"].font = TITLE_FONT
    ws1.merge_cells("A1:E1")
    ws1.row_dimensions[1].height = 28
    _style_header(ws1, 3, ["统计项目", "主要发现", "依据与建议"])
    cur = _write_rows(ws1, 4, [[_bidding_scenario_excel_copy(x.get("tag", "-")), _bidding_scenario_excel_copy(x.get("title", "-")), _bidding_scenario_excel_copy(x.get("body", "-"))] for x in (m.get("executive_highlights") or [])])
    cur += 1
    ws1.cell(row=cur, column=1, value="近12个月公开公告数（按月）").font = BOLD_FONT
    cur += 1
    _style_header(ws1, cur, ["月份", "当月公开标讯总量"], fill=SUB_FILL)
    cur = _write_rows(ws1, cur + 1, [[r["month"], r["count"]] for r in (m.get("monthly_trend") or [])], num_cols={2})
    cur += 1
    ws1.cell(row=cur, column=1, value="公开检索的公告金额分布").font = BOLD_FONT
    cur += 1
    _style_header(ws1, cur, ["金额档位", "近12个月标讯量", "占比(推算)"], fill=NAVY_FILL)
    _write_rows(ws1, cur + 1, [[r["range"], r["count"], r["share_display"]] for r in (m.get("amount_distribution") or [])], num_cols={2})
    _auto_fit_sheet(ws1, {1: 22, 2: 32, 3: 60})

    # Sheet 2: 主要中标企业
    ws2 = wb.create_sheet("主要中标企业")
    _style_header(ws2, 1, ["排名", "中标企业", "样本中标次数", "样本份额(推算)", "已披露中标额", "活跃省份", "最近中标", "代表标的", "典型采购方"])
    _write_rows(
        ws2, 2,
        [[i, w["winner"], w["win_count"], w["share_display"], w["amount_display"], w["regions"], w["latest_date"], w["subjects"], w["buyers"]] for i, w in enumerate(m.get("top_winners") or [], start=1)],
        num_cols={1, 3},
    )
    _auto_fit_sheet(ws2, {1: 8, 2: 34, 3: 14, 4: 16, 5: 18, 6: 22, 7: 14, 8: 34, 9: 30})

    # Sheet 3: 活跃甲方与区域机构结构
    ws3 = wb.create_sheet("采购单位及地区")
    _style_header(ws3, 1, ["排名", "采购甲方", "机构类型", "所在省份", "公告频次", "披露金额", "最近发布"])
    cur3 = _write_rows(
        ws3, 2,
        [[i, b["buyer"], b["sector"], b["region"], b["count"], b["amount_display"], b["latest_date"]] for i, b in enumerate(m.get("top_buyers") or [], start=1)],
        num_cols={1, 5},
    )
    cur3 += 1
    ws3.cell(row=cur3, column=1, value="采购单位类型分布").font = BOLD_FONT
    cur3 += 1
    _style_header(ws3, cur3, ["甲方机构类型", "样本公告数", "占比(%)"], fill=SUB_FILL)
    cur3 = _write_rows(ws3, cur3 + 1, [[s["name"], s["value"], s["pct"]] for s in (m.get("buyer_sector_dist") or [])], num_cols={2, 3})
    cur3 += 1
    ws3.cell(row=cur3, column=1, value="各省份公告数").font = BOLD_FONT
    cur3 += 1
    _style_header(ws3, cur3, ["省份", "样本公告数", "占比(%)"], fill=NAVY_FILL)
    _write_rows(ws3, cur3 + 1, [[r["name"], r["count"], r["pct"]] for r in (m.get("region_dist") or [])], num_cols={2, 3})
    _auto_fit_sheet(ws3, {1: 26, 2: 34, 3: 16, 4: 14, 5: 12, 6: 16, 7: 14})

    # Sheet 4: 行业标讯与金额补齐明细
    ws4 = wb.create_sheet("行业标讯明细台账")
    _style_header(ws4, 1, ["序号", "发布日期", "公告类型", "项目类型", "公告标题", "采购甲方", "机构类型", "省份", "中标企业", "披露金额", "标的物"])
    _write_rows(
        ws4, 2,
        [[r["index"], r["publish_date"], r["info_type"], r["project_type"], r["title"], r["buyer"], r["sector"], r["region"], r["winner"], r["amount_display"], r["subject"]] for r in (m.get("notice_rows") or [])],
        num_cols={1},
    )
    _auto_fit_sheet(ws4, {1: 8, 2: 14, 3: 12, 4: 10, 5: 46, 6: 30, 7: 14, 8: 12, 9: 30, 10: 16, 11: 30})

    # Sheet 5: 分页覆盖与数据口径
    _append_caliber_hygiene_glossary_sheet(
        wb,
        subject_name=kw,
        caliber_formal=m.get("caliber_formal") or {},
        hygiene=m.get("data_hygiene") or {},
        glossary=_SCENARIO_GLOSSARY["market"],
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 3. Editable Word (.docx) Renderer (compare & market)
# --------------------------------------------------------------------------- #

def _format_overlap_split(o: Mapping[str, Any], comp_names: Sequence[str]) -> str:
    bd = o.get("breakdown")
    if isinstance(bd, Mapping) and bd:
        parts = [f"{cn} {int(bd.get(cn) or 0)} 次" for cn in comp_names if cn in bd]
        if not parts:
            parts = [f"{k} {v} 次" for k, v in bd.items()]
        return " / ".join(parts)
    raw = _clean_text(o.get("breakdown_display"))
    return raw.replace(": ", " ").replace("｜", "/").replace("|", "/")


def _build_plan_a_compare_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str,
) -> pathlib.Path:
    """Build an institutional report using the observations for this group."""
    from chart_evidence import interpret
    from data_insights_engine import tokenize_insight_sentence
    from docx_report_kit import (
        CONTENT_WIDTH_CM,
        add_analysis_paragraph,
        add_b2b_cover_page,
        add_body_overview_dashboard,
        add_chapter_heading,
        add_figure_with_interpretation,
        add_plan_a_toc,
        add_three_line_table,
        init_plan_a_document,
    )
    from report_layout_flow import render_docx_data_insights_section

    model = (payload.get("core_analysis") or {}).get("competitor_compare") or {}
    peers = model.get("competitors") or []
    name = model.get("subject_name") or "多竞品对标"
    cards = model.get("executive_highlights") or []
    caliber = model.get("caliber_formal") or {}
    metrics = payload.get("metrics") or compare_report_metrics(model)
    years = model.get("shared_years") or []
    overlaps = model.get("overlapping_buyers") or []
    single_buyers = model.get("exclusive_buyers") or []
    ledger = model.get("recent_ledger") or []
    by_tag = {card["tag"]: card for card in cards}

    charts = _extract_labeled_svgs(cockpit_html).get("echarts") or []
    png_map = _rasterize_svgs_to_png_bytes([(cid, svg, width) for cid, _, svg, width in charts])
    figures = {title: png_map[cid] for cid, title, _, _ in charts}
    figure_counts: Dict[int, int] = {}

    def figure(chapter: int, key: str, source: str) -> None:
        title, _ = _COMPARE_CHART_COPY[key]
        if title in figures:
            figure_counts[chapter] = figure_counts.get(chapter, 0) + 1
            caption = f"图 {chapter}-{figure_counts[chapter]}：{title}"
            lead, detail = interpret(model["charts"][key])
            add_figure_with_interpretation(
                doc, png_bytes=figures[title], caption=caption, source_note=source,
                interpretation_lead=lead, interpretation_body=detail,
            )

    def analysis(tag: str, missing: str) -> None:
        card = by_tag.get(tag)
        add_analysis_paragraph(
            doc, lead_bold=card["title"].rstrip("。") + "。" if card else "",
            body_text=card["body"] if card else missing,
        )

    peer_names = [p["short_name"] for p in peers]
    doc = init_plan_a_document(
        header_left="招投标竞争情报深度研究报告 ｜ 竞品中标横向对标专报",
        header_right=name,
        footer_left="公开招投标中标统计与公告样本",
    )
    add_b2b_cover_page(
        doc, payload=payload, cover_bg_png=None, category_cn="B2B 商业竞争与招采情报 · 专项决策报告",
        category_en="ENTERPRISE COMPETITIVE INTELLIGENCE  ·  STRATEGIC BIDDING RESEARCH",
        subject_headline=name, report_subtitle="公开招投标竞争格局与终端客群研究报告",
        scope_tagline="对照历史中标、项目金额、区域分布与样本终端甲方",
        pillars=["年度中标走势", "金额档位", "区域分布", "终端甲方"],
        cover_meta=[
            ("研究对象", "、".join(p["name"] for p in peers)),
            ("报告类别", "离线样例演练数据" if (payload.get("data_source") or {}).get("dry_run") else "企业竞争与客户研究专报"),
            ("编制日期", str((payload.get("data_source") or {}).get("generated_at") or "-")[:10]),
        ],
    )
    add_body_overview_dashboard(
        doc,
        lead_thesis=cards[0]["title"] if cards else "本次公开中标资料概况",
        summary_text=" ".join(card["body"] for card in cards[:2]) or caliber.get("data_scope", ""),
        snapshot_metrics=[(m["label"], m["value"], m.get("hint", "")) for m in metrics[:5]],
        baseline_rows=[("数据范围", caliber.get("data_scope", "-")), ("配套材料", "竞品中标对标 Excel 台账")],
    )
    render_docx_data_insights_section(
        doc, payload.get("data_insights") or build_compare_data_insights(payload),
        tokenizer=tokenize_insight_sentence, compact=True, content_width_cm=CONTENT_WIDTH_CM,
        heading_space_before_pt=2.0,
    )
    add_chapter_heading(doc, "一、中标规模与年度趋势", "按已公布的历史统计年度对照", section_code="CHAPTER 01")
    analysis("中标走势", "当前资料未返回年度中标统计。对照表保留各企业已披露的其他指标，待取得年度数后再比较中标走势。")
    add_three_line_table(
        doc, caption="表 1-1 对标企业及主要中标指标",
        headers=["企业", "已列年度累计", "最近完整年度同比", "百万级占比", "样本确认中标"],
        rows=[
            [p["name"], _compare_count(p["hist_total_wins"]), p["yoy_label"],
             _compare_percent(p["large_100w_pct"]), _compare_count(p["sample_win_rows"])]
            for p in peers
        ],
        col_widths_cm=[4.8, 2.4, 4.4, 2.4, 2.6], right_align_cols={1, 3, 4},
        source_note="历史统计与明细采集分别计量。横线表示该项未披露或未达到可比条件。",
    )
    if years:
        add_three_line_table(
            doc, caption="表 1-2 已公布年度中标次数", headers=["年度", *peer_names],
            rows=[
                [_compare_year(year, model), *[_compare_count(p["trend_map"].get(year)) for p in peers]]
                for year in years
            ],
            col_widths_cm=[3.8] + [12.8 / len(peers)] * len(peers),
            source_note="编制当年为已披露进度，年度同比采用连续完整年度。",
        )
    figure(1, "yearly_line", "公开中标年度统计，编制当年按已披露进度统计")
    figure(1, "radar", "公开中标统计与确认中标样本。各维度以对标组最高观测值为基准。")

    add_chapter_heading(doc, "二、金额结构与区域分布", "区分金额档位统计与公告披露金额", section_code="CHAPTER 02")
    analysis("项目金额", "目前资料不足以推算百万级项目占比。请核对全部金额分档次数，或补齐 100 万至 500 万元和 500 万元及以上两档比例。")
    figure(2, "amount_bar", "公开中标金额分档统计")
    analysis("区域格局", "当前资料未返回中标区域统计。区域比较需要先核对各企业的公告统计范围和采购地点，再汇总各地区的中标次数。")
    add_three_line_table(
        doc, caption="表 2-1 各企业重点中标区域与标的",
        headers=["企业", "重点地区（中标次数）", "代表中标标的"],
        rows=[[p["name"], p["top_provinces_display"], p["top_subjects_display"]] for p in peers],
        col_widths_cm=[4.4, 5.6, 6.6],
    )
    figure(2, "province_bar", "公开中标区域统计")

    add_chapter_heading(doc, "三、终端甲方与代表项目", model.get("sample_source", ""), section_code="CHAPTER 03")
    analysis("样本终端甲方", "当前确认中标样本未识别出可用于比较的终端采购单位。甲方名单需结合结果公告中的实际采购主体核对，当前重合率记为缺失。")
    if overlaps:
        add_three_line_table(
            doc, caption="表 3-1 作为多个对标企业中标客户的终端甲方",
            headers=["终端采购单位", "各企业确认中标次数", "最近公告"],
            rows=[[o["buyer"], _format_overlap_split(o, peer_names), o["latest_date"]] for o in overlaps[:12]],
            col_widths_cm=[6.3, 7.5, 2.8],
            source_note="完整的重合终端甲方清单见配套 Excel 台账。",
        )
    if single_buyers:
        representative = {
            p["name"]: next((o for o in single_buyers if o["owner_full"] == p["name"]), None) for p in peers
        }
        add_three_line_table(
            doc, caption=f"表 3-{1 + bool(overlaps)} 各企业样本单方中标代表甲方",
            headers=["企业", "终端采购单位", "样本中标次数"],
            rows=[[row["owner"], row["buyer"], str(row["win_count"])] for row in representative.values() if row],
            col_widths_cm=[5.0, 8.3, 3.3],
        )
    awards = sorted(
        (row for row in ledger if row["role"] == "中标" and row.get("amount_wan") is not None),
        key=lambda row: row["amount_wan"], reverse=True,
    )[:8]
    if awards:
        add_three_line_table(
            doc, caption=f"表 3-{1 + bool(overlaps) + bool(single_buyers)} 样本中已披露金额的代表中标公告",
            headers=["日期", "中标企业", "公告标题", "披露金额"],
            rows=[[r["publish_date"], r["competitor"], r["title"], r["amount_display"]] for r in awards],
            col_widths_cm=[2.4, 3.0, 8.2, 3.0], right_align_cols={3},
            source_note="按公告披露的金额排序。候选公示单独列入配套台账。",
        )

    add_chapter_heading(doc, "附录一：口径与边界", "", section_code="APPENDIX 01")
    add_three_line_table(
        doc, caption="", headers=["口径维度", "说明"],
        rows=[["数据范围", caliber.get("data_scope", "-")], ["参考依据", caliber.get("reference_basis", "-")],
              ["需要注意的点", caliber.get("attention_text", "-")]],
        col_widths_cm=[3.2, 13.4], bold_cols={0},
    )
    add_chapter_heading(doc, "附录二：指标口径与专业术语注释", "", section_code="APPENDIX 02")
    add_three_line_table(
        doc, caption="", headers=["术语", "口径"], rows=_SCENARIO_GLOSSARY["compare"],
        col_widths_cm=[4.0, 12.6], bold_cols={0},
    )
    # Bind the links after all chapters and appendices exist.
    first = next(p._p for p in doc.paragraphs if p.text.startswith("一、中标规模"))
    for item in add_plan_a_toc(doc, [], page_break_after=False):
        first.addprevious(item)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


def build_scenario_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str,
) -> pathlib.Path:
    mode = resolve_scenario_mode(payload)
    if mode == "compare":
        return _build_plan_a_compare_docx(payload, output_path, cockpit_html=cockpit_html)

    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    meta = get_scenario_meta(mode)
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    is_dry = bool(ds.get("dry_run"))

    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.8)
    sec0.left_margin = Cm(2.0)
    sec0.right_margin = Cm(2.0)
    sec0.different_first_page_header_footer = True

    # Rasterize Cover BG + all 4 ECharts SVGs in one batched headless Chrome pass
    labeled_svgs = _extract_labeled_svgs(cockpit_html)
    batch: List[Tuple[str, str, int]] = [("cover_bg", _build_cover_bg_svg(), 1240)]
    for cid, _title, svg_str, w_px in labeled_svgs.get("echarts") or []:
        batch.append((cid, svg_str, w_px))
    png_map = _rasterize_svgs_to_png_bytes(batch)

    m = core.get("market_landscape") or {}
    kw = str(m.get("keyword") or "招投标行业")
    mk = m.get("kpis") or {}
    _add_cover_page(
        doc,
        subject_name=kw,
        search_mode=True,
        dry_run=is_dry,
        gen_date=gen_date,
        role_label=meta["label"],
        opp_on=False,
        deep_on=False,
        cover_bg_png=png_map.get("cover_bg"),
        cover_tag=meta["cover_tag"],
        sub_title=meta["docx_prefix"],
        pillars=["12个月景气走势", "全市场价格带拆解", "甲方结构与中标玩家格局"],
    )
    p_h = sec0.header.paragraphs[0]
    _style_run(p_h.add_run(f"{kw} · {meta['docx_prefix']}"), size=8.0, color=_MUTED)

    monthly_value, monthly_hint = market_monthly_count_copy(mk)
    _add_section_heading(doc, "一、招采规模、月度变化与金额分布", "按月统计公开标讯，并按金额区间核对公开项目")
    _add_sub_heading(doc, "1.1 主要统计指标与全市场四档金额区间")
    _add_styled_table(
        doc,
        ["核心指标", "统计结果", "口径说明"],
        [
            ["近12个月标讯总量", monthly_value, monthly_hint],
            ["近期有效标讯样本", f"{mk.get('sample_clean_count', 0)} 条", f"含中标结果公告 {mk.get('win_notice_count', 0)} 条，详情补齐金额 {mk.get('detail_enriched_count', 0)} 条"],
            ["活跃中标玩家与集中度", f"{mk.get('unique_winners', 0)} 家", f"样本 CR3 约 {float(mk.get('cr3_pct') or 0):.2f}% ｜ CR5 约 {float(mk.get('cr5_pct') or 0):.2f}%"],
            ["500万元以上大单占比", f"约 {float(mk.get('large_500w_pct') or 0):.2f}%", f"已披露中标额合计 {mk.get('disclosed_amt_display', '-')}"],
        ],
        [4.0, 3.6, 9.4],
    )
    amt_dist = list(m.get("amount_distribution") or [])
    if amt_dist:
        _add_styled_table(
            doc,
            ["金额档位", "近12个月标讯量", "占比（推算）"],
            [[r["range"], f"{int(r.get('count') or 0):,} 条", r["share_display"]] for r in amt_dist],
            [5.0, 6.0, 6.0],
        )
    sub_idx = 2
    sector_dist = list(m.get("buyer_sector_dist") or [])
    if sector_dist:
        _add_sub_heading(doc, f"1.{sub_idx} 采购甲方机构类型结构分布")
        sub_idx += 1
        _add_styled_table(
            doc,
            ["甲方机构类型", "样本公告数", "样本占比（推算）"],
            [
                [_clean_text(s.get("name")), f"{int(s.get('value') or 0):,} 条", f"约 {float(s.get('pct') or 0):.2f}%"]
                for s in sector_dist
            ],
            [6.0, 5.5, 5.5],
        )
    region_dist = list(m.get("region_dist") or [])
    if region_dist:
        top_reg = region_dist[:12]
        _add_sub_heading(doc, f"1.{sub_idx} 招采区域热度分布（Top {len(top_reg)} 省份）")
        sub_idx += 1
        _add_styled_table(
            doc,
            ["#", "省份", "样本公告数", "样本占比（推算）"],
            [
                [str(i), _clean_text(r.get("name")), f"{int(r.get('count') or 0):,} 条", f"约 {float(r.get('pct') or 0):.2f}%"]
                for i, r in enumerate(top_reg, start=1)
            ],
            [1.4, 5.6, 5.0, 5.0],
        )
    if any(png_map.get(cid) for cid, _, _, _ in (labeled_svgs.get("echarts") or [])):
        _add_sub_heading(doc, f"1.{sub_idx} 招采趋势和项目分布")
        for idx, (cid, ctitle, _svg, _w) in enumerate(labeled_svgs.get("echarts") or [], start=1):
            if png_map.get(cid):
                _add_figure_block(doc, f"图 {idx}：{ctitle}", png_map[cid], width_cm=15.8)

    _add_section_heading(doc, "二、头部中标玩家格局与活跃采购甲方", "本地筛选含中标结果公告构建玩家排行，并隔离招标代理提纯活跃甲方")
    winners = list(m.get("top_winners") or [])
    _add_sub_heading(doc, f"2.1 头部中标玩家排行（Top {min(len(winners), 15)} / 共 {len(winners)} 家）")
    _add_styled_table(
        doc,
        ["#", "中标企业", "频次", "份额(推算)", "披露中标额", "活跃省份", "代表标的"],
        [[str(i), w["winner"], str(w["win_count"]), w["share_display"], w["amount_display"], w["regions"], w["subjects"]] for i, w in enumerate(winners[:15], start=1)],
        [0.9, 4.6, 1.2, 2.0, 2.3, 2.2, 3.8],
    )
    buyers = list(m.get("top_buyers") or [])
    _add_sub_heading(doc, f"2.2 活跃终端采购甲方排行（Top {min(len(buyers), 15)} / 共 {len(buyers)} 家）")
    _add_styled_table(
        doc,
        ["#", "采购甲方", "机构类型", "省份", "公告数", "披露金额", "最近发布"],
        [
            [str(i), b["buyer"], b["sector"], b["region"], str(b["count"]), _clean_text(b.get("amount_display")), b["latest_date"]]
            for i, b in enumerate(buyers[:15], start=1)
        ],
        [0.9, 5.4, 2.3, 1.6, 1.4, 2.8, 2.6],
    )
    agents = list(m.get("top_agents") or [])
    if agents:
        ag_txt = "；".join(f"{_clean_text(a.get('agent'))}（{int(a.get('count') or 0)}次）" for a in agents[:10])
        p_ag = doc.add_paragraph()
        p_ag.paragraph_format.space_before = Pt(2)
        p_ag.paragraph_format.space_after = Pt(6)
        _style_run(p_ag.add_run(f"活跃招标代理机构 Top {min(len(agents), 10)}："), size=8.6, bold=True, color=_NAVY)
        _style_run(p_ag.add_run(ag_txt), size=8.4, color=_MUTED)

    notices = list(m.get("notice_rows") or [])
    amt_notices = [r for r in notices if _clean_text(r.get("amount_display")) != "-"]
    other_notices = [r for r in notices if _clean_text(r.get("amount_display")) == "-"]
    picked_notices = (amt_notices + other_notices)[:35]
    _add_section_heading(
        doc,
        "三、细分行业代表性标讯与已补齐金额明细台账",
        f"精选前 {len(picked_notices)} / 共 {len(notices)} 条有效标讯（优先收录全部 {len(amt_notices)} 条已补齐真实金额公告及近期代表标讯）",
    )
    notice_tbl_rows: List[List[str]] = []
    for r in picked_notices:
        title_s = _clean_text(r.get("title"))
        subj_s = _clean_text(r.get("subject"))
        title_cell = f"{title_s}（标的：{subj_s}）" if subj_s != "-" else title_s
        buyer_s = _clean_text(r.get("buyer"))
        reg_s = _clean_text(r.get("region"))
        sec_s = _clean_text(r.get("sector"))
        meta_bits = [x for x in (reg_s, sec_s) if x != "-"]
        buyer_cell = f"{buyer_s}（{'·'.join(meta_bits)}）" if (buyer_s != "-" and meta_bits) else buyer_s
        notice_tbl_rows.append([
            _clean_text(r.get("publish_date")),
            _clean_text(r.get("info_type")),
            title_cell,
            buyer_cell,
            _clean_text(r.get("winner")),
            _clean_text(r.get("amount_display")),
        ])
    _add_styled_table(
        doc,
        ["发布日期", "公告类型", "公告标题与标的", "采购甲方与区域", "中标企业", "金额"],
        notice_tbl_rows or [["-", "-", "当前暂无代表性标讯明细", "-", "-", "-"]],
        [2.0, 1.7, 5.0, 3.7, 2.6, 2.0],
    )
    p_note = doc.add_paragraph()
    p_note.paragraph_format.space_before = Pt(0)
    p_note.paragraph_format.space_after = Pt(6)
    _style_run(
        p_note.add_run(
            f"注：本表精选展示前 {len(picked_notices)} / 共 {len(notices)} 条有效标讯（已优先收录全部 {len(amt_notices)} 条详情补齐真实中标金额的公告），本次行业样本全量共 {len(notices)} 条。"
        ),
        size=8.3,
        color=_MUTED,
    )

    cf = m.get("caliber_formal") or {}
    _add_section_heading(doc, "口径与边界", "数据范围、参考依据与阅读提示")
    _add_styled_table(
        doc,
        ["口径项", "详细说明"],
        [
            ["数据范围", _clean_text(cf.get("data_scope"))],
            ["参考依据", _clean_text(cf.get("reference_basis"))],
            ["需要注意的点", _clean_text(cf.get("attention_text"))],
        ],
        [3.4, 13.6],
    )

    _add_section_heading(doc, "指标口径与专业术语注释", "")
    _add_styled_table(
        doc,
        ["专业术语 / 指标", "口径定义与解读提示"],
        [[t, d] for t, d in _SCENARIO_GLOSSARY["market"]],
        [4.2, 12.8],
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 4. IM Markdown Brief Renderer (compare & market)
# --------------------------------------------------------------------------- #

def render_scenario_brief_markdown(payload: Mapping[str, Any]) -> str:
    mode = resolve_scenario_mode(payload)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"

    if mode == "compare":
        m = core.get("competitor_compare") or {}
        sname = str(m.get("subject_name") or "竞品对标")
        cf = m.get("caliber_formal") or {}
        hyg = m.get("data_hygiene") or {}
        comps = list(m.get("competitors") or [])
        overlaps = list(m.get("overlapping_buyers") or [])
        exclusives = list(m.get("exclusive_buyers") or [])
        years = list(m.get("shared_years") or [])[-2:]
        year_labels = " / ".join(_compare_year(y, m) for y in years) or "已列年度"
        lines: List[str] = [
            f"# 竞品中标对标速报 · {sname}",
            "",
            "## 一、核心竞争研判",
            "",
        ]
        for c in (m.get("executive_highlights") or [])[:4]:
            lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")
        lines.extend([
            "",
            "## 二、口径与边界",
            "",
            f"- **数据范围**：{cf.get('data_scope', '-')}",
            f"- **参考依据**：{cf.get('reference_basis', '-')}",
            f"- **需要注意的点**：{cf.get('attention_text', '-')}",
            "",
            "## 三、竞品核心指标横向对照",
            "",
            f"| 对标企业 | 历史累计中标 | {year_labels} | 年度同比 | 百万级大单占比(推算) | 覆盖省数 | 核心标的 |",
            "| --- | ---: | --- | --- | --- | ---: | --- |",
        ])
        for c in comps:
            wins = " / ".join(_compare_count(c["trend_map"].get(y)) for y in years) or "-"
            lines.append(
                f"| **{c['short_name']}** | {_compare_count(c['hist_total_wins'])} | {wins} | {c['yoy_label']} | "
                f"{_compare_percent(c['large_100w_pct'])} | {c['province_count'] if c['province_map'] else '-'} | "
                f"{c['top_subjects_display']} |"
            )
        lines.extend(["", f"## 四、重合终端甲方（共 {len(overlaps)} 家）与样本单方中标甲方", ""])
        if overlaps:
            for o in overlaps[:10]:
                lines.append(f"- **重合甲方**：`{o['buyer']}`（{o['region']}）｜{o['breakdown_display']}｜最近 {o['latest_date']}")
        else:
            lines.append("- 当前近期样本暂未发现重合终端甲方。")
        lines.append("")
        for e in exclusives[:8]:
            lines.append(f"- **[{e['owner']} 样本单方中标]** `{e['buyer']}`（{e['region']}，近期中标 {e['win_count']} 次，最近 {e['latest_date']}）")
        lines.extend([
            "",
            "## 五、数据问题发现以及处理方式",
            "",
            f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}",
        ])
        for fa in (hyg.get("findings_and_actions") or []):
            lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
        lines.extend(["", "## 六、指标口径与专业术语注释", ""])
        for t, d in _SCENARIO_GLOSSARY["compare"]:
            lines.append(f"- **{t}**：{d}")
        lines.extend(["", "---", f"注：完整图表与台账请查看同目录 `.docx` 和 `.xlsx` 文件（生成时间：{gen_date}）。"])
        return "\n".join(lines).rstrip() + "\n"

    # market
    m = core.get("market_landscape") or {}
    kw = str(m.get("keyword") or "招投标行业")
    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or {}
    kpis = m.get("kpis") or {}
    winners = list(m.get("top_winners") or [])
    buyers = list(m.get("top_buyers") or [])
    monthly_value, monthly_hint = market_monthly_count_copy(kpis)
    lines = [
        f"# 细分行业市场格局速报 · {kw}",
        "",
        "## 一、行业景气度与竞争格局核心研判",
        "",
    ]
    for c in (m.get("executive_highlights") or [])[:4]:
        lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")
    lines.extend([
        "",
        "## 二、口径与边界",
        "",
        f"- **数据范围**：{cf.get('data_scope', '-')}",
        f"- **参考依据**：{cf.get('reference_basis', '-')}",
        f"- **需要注意的点**：{cf.get('attention_text', '-')}",
        "",
        "## 三、核心量化指标与价格带",
        "",
        f"- **近12个月标讯总量** {monthly_value}（{monthly_hint}）",
        f"- **近期有效样本**：`{kpis.get('sample_clean_count', 0)} 条`（含中标公告 `{kpis.get('win_notice_count', 0)} 条`，详情补齐金额 `{kpis.get('detail_enriched_count', 0)} 条`）",
        f"- **活跃中标玩家**：`{kpis.get('unique_winners', 0)} 家`（样本 CR3 `约 {kpis.get('cr3_pct', 0):.2f}%` / CR5 `约 {kpis.get('cr5_pct', 0):.2f}%`）",
        f"- **500万以上占比**：`约 {kpis.get('large_500w_pct', 0):.2f}%`（已披露中标额合计 `{kpis.get('disclosed_amt_display', '-')}`）",
        "",
        "### 全市场四档金额区间分布",
        "",
        "| 金额档位 | 近12个月标讯量 | 占比（推算） |",
        "| --- | ---: | --- |",
    ])
    for r in (m.get("amount_distribution") or []):
        lines.append(f"| **{r['range']}** | `{r['count']:,} 条` | {r['share_display']} |")
    lines.extend(["", "## 四、头部中标玩家与活跃采购甲方", ""])
    for w in winners[:8]:
        lines.append(f"- **中标玩家**：`{w['winner']}`｜中标 {w['win_count']} 次（{w['share_display']}）｜披露额 {w['amount_display']}｜地区：{w['regions']}")
    lines.append("")
    for b in buyers[:6]:
        lines.append(f"- **活跃甲方**：`{b['buyer']}`（{b['sector']} · {b['region']}）｜发布 {b['count']} 条｜最近 {b['latest_date']}")
    lines.extend([
        "",
        "## 五、数据问题发现以及处理方式",
        "",
        f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}",
    ])
    for fa in (hyg.get("findings_and_actions") or []):
        lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
    lines.extend(["", "## 六、指标口径与专业术语注释", ""])
    for t, d in _SCENARIO_GLOSSARY["market"]:
        lines.append(f"- **{t}**：{d}")
    lines.extend(["", "---", f"注：完整交互式市场格局看板、图表与可编辑台账请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成时间：{gen_date}）。"])
    return "\n".join(lines).rstrip() + "\n"
