#!/usr/bin/env python3
"""Generate Bid-Decision, Opportunity Strategy & Compliance Review Memo (.docx) for bidding-skill.

Features:
  - Dedicated Page-1 Institutional Executive Cover (Navy Hero Banner, 4-KPI Strip,
    2x2 Executive Decision Cards mirroring the PDF cover, Directory & Meta bar).
  - All Offline Charts Embedded as Crisp 2x Retina PNGs (Dual-Portrait Annual Trend
    Charts, 4 Core ECharts Charts, and L3/L4 Forensic Network Graph) via a single
    batched Playwright Chromium render using the exact SVGs from deliver_bidding_cockpit.py.
  - Strict zero-empty-shell pruning when optional modules are disabled.
"""
from __future__ import annotations

import html as _html
import io
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

from bidding_scenarios import get_scenario_meta, resolve_scenario_mode
from bidding_visuals import BIDDING_GLOSSARY, sanitize_scope_copy
from deliver_bidding_cockpit import _build_executive_summary_cards, render_cockpit_html
from opportunity_model import build_bidding_opportunity_model

_NAVY = "0B3768"
_COVER_BG = "0B2545"
_COVER_DARK = "071A33"
_COVER_COBALT = "1A6FD1"
_COVER_GOLD = "D4AF6A"
_COVER_GOLD_LIGHT = "E2C17A"
_ACCENT = "0369A1"
_SLATE = "334155"
_MUTED = "64748B"
_INK = "0F172A"
_RISK = "B91C1C"
_WARN = "B45309"
_UP = "047857"

_LIGHT_BG = "E8F1FA"
_ZEBRA_BG = "F8FBFF"
_AMBER_BG = "FEF3C7"
_RED_BG = "FEE2E2"
_GREEN_BG = "ECFDF5"
_PANEL_BG = "F8FAFC"

_CN_NUMS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]

_TONE_STYLE: Dict[str, Tuple[str, str]] = {
    "navy": (_NAVY, _LIGHT_BG),
    "accent": (_ACCENT, _LIGHT_BG),
    "warn": (_WARN, _AMBER_BG),
    "risk": (_RISK, _RED_BG),
    "ok": (_UP, _GREEN_BG),
}

# Single-pass semantic highlighter mirroring bidding_visuals.py 7-class highlight taxonomy
_HL_TOKEN_RE = re.compile(
    r"(?P<tag>【[^】]{1,42}】)"
    r"|(?P<warn>《[^》]{2,36}》(?:第[0-9一二三四五六七八九十]+条)?|间隔不均衡|公开性边界|统计口径分层|需人工复核|审慎核查|合规核查(?:\([^)]+\))?)"
    r"|(?P<risk>拦截\s*\d+\s*条|依据不足的周期估计|已过期\s*\d+\s*天|过期失效|疑似串标|异常重复|伪高频|下降\s*\d+(?:\.\d+)?%|同比\s*-\d+(?:\.\d+)?%|风险预警|红线预警|阶段回落|暂未披露)"
    r"|(?P<up>招中标双向均衡活跃型主体|高频规模化采购甲方|经核查可用|优先推进|高可信|显著交付优势|正向增长|持续增长|在期有效|前置窗口|P0\s*立即跟进|P0\s*跟踪立项进度)"
    r"|(?P<act>供应商入库|技术标前置对接|技术规格书|二次配套分包|联合体协同|跟踪立项进度|定向跟进|原件核验|围串标排查|联合体投标)"
    r"|(?P<kw>「[^」]{1,42}」)"
    r"|(?P<num>(?:CR[1-5]\s*约?\s*|约\s*)?\d[\d,]*(?:\.\d+)?(?:\s*(?:亿元|万元|万|%|项|条|家|次|个年度|天|个月|年))|P[012](?:/P[12])?|\b20\d{2}-\d{2}-\d{2}\b)"
)

_HL_STYLE_MAP: Dict[str, Tuple[str, bool]] = {
    "tag": (_NAVY, True),
    "warn": (_WARN, True),
    "risk": (_RISK, True),
    "up": (_UP, True),
    "act": (_ACCENT, True),
    "kw": (_NAVY, True),
    "num": (_ACCENT, True),
}


def _clean_text(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    if isinstance(val, (list, tuple)):
        parts = [str(x).strip() for x in val if x not in (None, "", [], {})]
        txt = "、".join(parts)
    else:
        txt = str(val)
    txt = sanitize_scope_copy(txt)
    txt = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt or default


def _set_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(old)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    after_shd = {qn("w:noWrap"), qn("w:tcMar"), qn("w:textDirection"), qn("w:tcFitText"), qn("w:vAlign"), qn("w:hideMark")}
    for idx, child in enumerate(list(tc_pr)):
        if child.tag in after_shd:
            tc_pr.insert(idx, shd)
            return
    tc_pr.append(shd)


def _set_cell_borders(
    cell,
    *,
    top: Optional[Tuple[str, int]] = None,
    bottom: Optional[Tuple[str, int]] = None,
    left: Optional[Tuple[str, int]] = None,
    right: Optional[Tuple[str, int]] = None,
) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:tcBorders")):
        tc_pr.remove(old)
    parts: List[str] = []
    for side, spec in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        if spec is None:
            parts.append(f'<w:{side} w:val="none"/>')
        else:
            col, sz = spec
            parts.append(f'<w:{side} w:val="single" w:sz="{sz}" w:space="0" w:color="{col}"/>')
    bdr = parse_xml(f'<w:tcBorders {nsdecls("w")}>{"".join(parts)}</w:tcBorders>')
    after_bdr = {qn("w:shd"), qn("w:noWrap"), qn("w:tcMar"), qn("w:textDirection"), qn("w:tcFitText"), qn("w:vAlign"), qn("w:hideMark")}
    for idx, child in enumerate(list(tc_pr)):
        if child.tag in after_bdr:
            tc_pr.insert(idx, bdr)
            return
    tc_pr.append(bdr)


def _set_margins(cell, *, top: int = 75, bottom: int = 75, left: int = 105, right: int = 105) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(old)
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    after_mar = {qn("w:textDirection"), qn("w:tcFitText"), qn("w:vAlign"), qn("w:hideMark")}
    for idx, child in enumerate(list(tc_pr)):
        if child.tag in after_mar:
            tc_pr.insert(idx, tc_mar)
            return
    tc_pr.append(tc_mar)


def _insert_tbl_borders(tbl_pr, xml_str: str) -> None:
    for old in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(old)
    borders = parse_xml(xml_str)
    for idx, child in enumerate(list(tbl_pr)):
        if child.tag in (qn("w:shd"), qn("w:tblLayout"), qn("w:tblCellMar"), qn("w:tblLook")):
            tbl_pr.insert(idx, borders)
            return
    tbl_pr.append(borders)


def _set_table_borders(table, inner_color: str = "CBD5E1") -> None:
    _insert_tbl_borders(
        table._tbl.tblPr,
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{_NAVY}"/>'
        '<w:left w:val="none"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{_NAVY}"/>'
        '<w:right w:val="none"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{inner_color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{inner_color}"/>'
        '</w:tblBorders>',
    )


def _set_box_borders(table, border_color: str = "CBD5E1", sz: int = 6) -> None:
    _insert_tbl_borders(
        table._tbl.tblPr,
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        '</w:tblBorders>',
    )


def _set_no_borders(table) -> None:
    _insert_tbl_borders(
        table._tbl.tblPr,
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none"/>'
        '<w:left w:val="none"/>'
        '<w:bottom w:val="none"/>'
        '<w:right w:val="none"/>'
        '<w:insideH w:val="none"/>'
        '<w:insideV w:val="none"/>'
        '</w:tblBorders>',
    )


def _set_east_asia_font(run, font_name: str = "PingFang SC") -> None:
    run.font.name = font_name
    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    r_fonts.set(qn("w:ascii"), font_name)
    r_fonts.set(qn("w:hAnsi"), font_name)
    r_fonts.set(qn("w:eastAsia"), font_name)


def _style_run(run, *, size: float = 9.0, bold: bool = False, color: str = _INK) -> None:
    _set_east_asia_font(run, "PingFang SC")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def _add_highlighted_runs(
    paragraph,
    text: Any,
    *,
    base_size: float = 9.0,
    base_color: str = _INK,
    base_bold: bool = False,
) -> None:
    clean = _clean_text(text, default="-")
    if clean == "-":
        _style_run(paragraph.add_run("-"), size=base_size, bold=base_bold, color=_MUTED)
        return
    pos = 0
    for m in _HL_TOKEN_RE.finditer(clean):
        if m.start() > pos:
            _style_run(
                paragraph.add_run(clean[pos:m.start()]),
                size=base_size,
                bold=base_bold,
                color=base_color,
            )
        grp = m.lastgroup or "num"
        hl_color, hl_bold = _HL_STYLE_MAP.get(grp, (_ACCENT, True))
        _style_run(
            paragraph.add_run(m.group(0)),
            size=base_size,
            bold=hl_bold,
            color=hl_color,
        )
        pos = m.end()
    if pos < len(clean):
        _style_run(
            paragraph.add_run(clean[pos:]),
            size=base_size,
            bold=base_bold,
            color=base_color,
        )


def _add_section_heading(doc: docx.Document, title: str, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(11)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _style_run(p.add_run(title), size=11.5, bold=True, color=_NAVY)

    p_pr = p._p.get_or_add_pPr()
    p_bdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="3" w:color="{_NAVY}"/></w:pBdr>'
    )
    after_bdr = {
        qn("w:shd"), qn("w:tabs"), qn("w:suppressAutoHyphens"), qn("w:kinsoku"),
        qn("w:wordWrap"), qn("w:overflowPunct"), qn("w:topLinePunct"), qn("w:autoSpaceDE"),
        qn("w:autoSpaceDN"), qn("w:bidi"), qn("w:adjustRightInd"), qn("w:snapToGrid"),
        qn("w:spacing"), qn("w:ind"), qn("w:contextualSpacing"), qn("w:mirrorIndents"),
        qn("w:suppressOverlap"), qn("w:jc"), qn("w:textDirection"), qn("w:textAlignment"),
        qn("w:textboxTightWrap"), qn("w:outlineLvl"), qn("w:divId"), qn("w:cnfStyle"), qn("w:rPr"),
    }
    inserted = False
    for idx, child in enumerate(list(p_pr)):
        if child.tag in after_bdr:
            p_pr.insert(idx, p_bdr)
            inserted = True
            break
    if not inserted:
        p_pr.append(p_bdr)

    if subtitle:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(4)
        sp.paragraph_format.keep_with_next = True
        _style_run(sp.add_run(_clean_text(subtitle, "")), size=8.5, color=_MUTED)


def _add_sub_heading(doc: docx.Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _style_run(p.add_run(title), size=10.0, bold=True, color=_ACCENT)


def _add_callout(
    doc: docx.Document,
    title: str,
    body_lines: Sequence[str],
    *,
    bg_hex: str = _LIGHT_BG,
    border_hex: str = _NAVY,
) -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _insert_tbl_borders(
        tbl._tbl.tblPr,
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none"/>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{border_hex}"/>'
        '<w:bottom w:val="none"/>'
        '<w:right w:val="none"/>'
        '</w:tblBorders>',
    )
    row = tbl.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    cell = row.cells[0]
    cell.width = Cm(17.4)
    _set_shading(cell, bg_hex)
    _set_margins(cell, top=85, bottom=85, left=140, right=125)

    p0 = cell.paragraphs[0]
    p0.paragraph_format.space_before = Pt(0)
    p0.paragraph_format.space_after = Pt(3 if body_lines else 0)
    _style_run(p0.add_run(_clean_text(title, "")), size=9.5, bold=True, color=border_hex)
    for idx, line in enumerate(body_lines):
        if not str(line or "").strip():
            continue
        p = cell.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0 if idx == len(body_lines) - 1 else 3)
        _add_highlighted_runs(p, line, base_size=8.8, base_color=_SLATE)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def _add_styled_table(
    doc: docx.Document,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    widths_cm: Sequence[float],
    *,
    bold_first_col: bool = True,
    highlight_cols: set[int] | None = None,
    empty_note: str = "",
    cell_pad_v: int = 60,
) -> None:
    if not rows:
        if empty_note:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(5)
            _style_run(p.add_run(f"• {_clean_text(empty_note, '')}"), size=8.8, color=_MUTED)
        return

    hl_cols = highlight_cols or set()
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_table_borders(tbl)

    hdr_row = tbl.rows[0]
    hdr_tr_pr = hdr_row._tr.get_or_add_trPr()
    hdr_tr_pr.append(OxmlElement("w:tblHeader"))
    hdr_tr_pr.append(OxmlElement("w:cantSplit"))
    for i, h in enumerate(headers):
        c = hdr_row.cells[i]
        c.width = Cm(widths_cm[i])
        _set_shading(c, _NAVY)
        _set_margins(c, top=75, bottom=75, left=95, right=95)
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = c.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        _style_run(p.add_run(str(h)), size=8.8, bold=True, color="FFFFFF")

    for r_i, r_vals in enumerate(rows):
        row = tbl.rows[r_i + 1]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        bg = _ZEBRA_BG if r_i % 2 == 1 else "FFFFFF"
        for c_i, val in enumerate(r_vals):
            c = row.cells[c_i]
            c.width = Cm(widths_cm[c_i])
            _set_shading(c, bg)
            _set_margins(c, top=cell_pad_v, bottom=cell_pad_v, left=95, right=95)
            c.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            p = c.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            txt = _clean_text(val, default="-")
            if c_i in hl_cols:
                _add_highlighted_runs(
                    p,
                    txt,
                    base_size=8.4,
                    base_color=_INK,
                    base_bold=(bold_first_col and c_i == 0),
                )
            else:
                _style_run(
                    p.add_run(txt),
                    size=8.4,
                    bold=(bold_first_col and c_i == 0),
                    color=_INK if txt != "-" else _MUTED,
                )

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


# --------------------------------------------------------------------------- #
# Chart Extraction & Single-Batch 2x Retina PNG Rasterizer (Playwright)
# --------------------------------------------------------------------------- #

def _extract_labeled_svgs(cockpit_html: str) -> Dict[str, Any]:
    """Extract and classify all static SVGs already rendered inside cockpit_html."""
    out: Dict[str, Any] = {
        "tender_trend": None,
        "win_trend": None,
        "echarts": [],
        "forensic_network": None,
    }
    if not cockpit_html or "<svg" not in cockpit_html:
        return out

    # 1. ECharts chart cards (exact titles & static SVGs)
    for idx, m in enumerate(
        re.finditer(
            r'<div class="chart-card">[\s\S]*?<div class="panel-title"><span>([^<]+)</span>[\s\S]*?(<svg[\s\S]*?</svg>)',
            cockpit_html,
        ),
        start=1,
    ):
        title = _html.unescape(m.group(1)).strip()
        svg = m.group(2)
        out["echarts"].append((f"echarts_{idx}", title, svg, 960))

    # 2. Dual-portrait annual trend sparklines (tender & win)
    m_tender = re.search(
        r'年度招标发包趋势与节奏[\s\S]{0,600}?(<svg[\s\S]*?</svg>)',
        cockpit_html,
    )
    if m_tender:
        out["tender_trend"] = ("tender_trend", "招标画像 · 年度招标发包趋势与节奏", m_tender.group(1), 560)

    m_win = re.search(
        r'年度中标趋势与发标节奏[\s\S]{0,600}?(<svg[\s\S]*?</svg>)',
        cockpit_html,
    )
    if m_win:
        out["win_trend"] = ("win_trend", "中标画像 · 年度中标趋势与发标节奏", m_win.group(1), 560)

    # 3. Forensic bipartite network SVG
    m_net = re.search(
        r'(<svg[^>]*viewBox="0 0 880 \d+"[\s\S]*?</svg>)',
        cockpit_html,
    )
    if m_net:
        # Replace CSS variable background if any so standalone render has crisp white card background
        net_svg = m_net.group(1).replace("background:var(--bg);", "background:#ffffff;").replace("border:1px solid var(--border);", "border:none;")
        out["forensic_network"] = ("forensic_network", "招中标主体与疑似关联网络图谱", net_svg, 900)

    return out


def _build_cover_bg_svg() -> str:
    """Build a crisp full-bleed A4 (840x1188 = 210x297mm) hardcover book background SVG (zero text)."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 1188" width="840" height="1188">'
        '<defs>'
        '<linearGradient id="bgTop" x1="0" y1="0" x2="0.85" y2="1">'
        '<stop offset="0%" stop-color="#102F57"/>'
        '<stop offset="52%" stop-color="#0B2444"/>'
        '<stop offset="100%" stop-color="#081B35"/>'
        '</linearGradient>'
        '<linearGradient id="bgBot" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#071931"/>'
        '<stop offset="100%" stop-color="#051123"/>'
        '</linearGradient>'
        '<linearGradient id="spineShadow" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#030B17" stop-opacity="0.48"/>'
        '<stop offset="100%" stop-color="#030B17" stop-opacity="0"/>'
        '</linearGradient>'
        '</defs>'
        # Main upper cover stage (y=0..720, i.e. 0..18.0cm)
        '<rect x="0" y="0" width="840" height="720" fill="url(#bgTop)"/>'
        # Subtle architectural executive arcs in upper-right corner (understated, 7-10% opacity)
        '<circle cx="760" cy="190" r="340" fill="none" stroke="#60A5FA" stroke-opacity="0.08" stroke-width="1.5"/>'
        '<circle cx="760" cy="190" r="250" fill="none" stroke="#D4AF6A" stroke-opacity="0.10" stroke-width="1.2"/>'
        '<circle cx="760" cy="190" r="160" fill="none" stroke="#93C5FD" stroke-opacity="0.08" stroke-width="1"/>'
        '<line x1="500" y1="0" x2="840" y2="340" stroke="#93C5FD" stroke-opacity="0.06" stroke-width="1"/>'
        '<line x1="580" y1="0" x2="840" y2="260" stroke="#D4AF6A" stroke-opacity="0.08" stroke-width="1"/>'
        # Lower darker colophon panel (y=720..1188, i.e. 18.0..29.7cm)
        '<rect x="0" y="720" width="840" height="468" fill="url(#bgBot)"/>'
        # Crisp champagne-gold horizon rule separating cover stage and colophon band
        '<rect x="0" y="719" width="840" height="2.2" fill="#D4AF6A"/>'
        # Subtle left hardcover book-spine depth gradient
        '<rect x="0" y="0" width="26" height="1188" fill="url(#spineShadow)"/>'
        # Top edge-to-edge dual-tone spine ribbon (Gold 5.4cm + Cobalt 15.6cm)
        '<rect x="0" y="0" width="216" height="22" fill="#D4AF6A"/>'
        '<rect x="216" y="0" width="624" height="22" fill="#1A6FD1"/>'
        # Bottom edge-to-edge dual-tone finish ribbon
        '<rect x="0" y="1170" width="216" height="18" fill="#D4AF6A"/>'
        '<rect x="216" y="1170" width="624" height="18" fill="#1A6FD1"/>'
        '</svg>'
    )


from chart_evidence import bind_chart_sources, launch_chart_browser


@bind_chart_sources
def _rasterize_svgs_to_png_bytes(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    """Batch-render (key, svg_str, css_width_px) into 2x retina PNG bytes in ONE Playwright page."""
    if not items:
        return {}
    blocks: List[str] = []
    for idx, (key, svg, width_px) in enumerate(items):
        is_bleed = key == "_cover_bg"
        wrap_style = (
            f"display:inline-block;background:transparent;padding:0;width:{int(width_px)}px;box-sizing:border-box;"
            if is_bleed
            else f"display:inline-block;background:#ffffff;padding:8px 10px;width:{int(width_px)}px;box-sizing:border-box;"
        )
        blocks.append(
            f'<div class="svg-wrap" id="svg_{idx}" data-key="{_html.escape(key, quote=True)}" style="{wrap_style}">'
            f'{svg}</div>'
        )
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:12px;background:#ffffff;"
        "font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC','Noto Sans SC','Source Han Sans SC','WenQuanYi Micro Hei',sans-serif;}"
        ".svg-wrap{margin-bottom:16px;}"
        ".svg-wrap svg{display:block;width:100%;height:auto;}"
        "</style></head><body>" + "".join(blocks) + "</body></html>"
    )
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise RuntimeError(f"Word 图表栅格化需要 Playwright + Chromium：{exc}") from exc

    png_map: Dict[str, bytes] = {}
    with sync_playwright() as p:
        browser = launch_chart_browser(p)
        try:
            ctx = browser.new_context(viewport={"width": 1080, "height": 1400}, device_scale_factor=2)
            page = ctx.new_page()
            page.set_content(doc_html, wait_until="load")
            for idx, (key, _, _) in enumerate(items):
                png_bytes = page.locator(f"#svg_{idx}").screenshot(type="png")
                if not png_bytes:
                    raise RuntimeError(f"图表 {key} 栅格化返回空图片")
                png_map[key] = png_bytes
        finally:
            browser.close()
    return png_map


def _add_figure_block(
    doc: docx.Document,
    title: str,
    png_bytes: bytes,
    *,
    width_cm: float = 16.4,
    caption_note: str = "",
) -> None:
    """Embed a crisp 2x retina chart PNG inside a bordered, page-break-safe institutional figure frame."""
    tbl = doc.add_table(rows=2, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_box_borders(tbl, border_color="CBD5E1", sz=6)

    # Header strip row
    r0 = tbl.rows[0]
    r0._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    c0 = r0.cells[0]
    c0.width = Cm(17.4)
    _set_shading(c0, _PANEL_BG)
    _set_margins(c0, top=65, bottom=65, left=120, right=120)
    p0 = c0.paragraphs[0]
    p0.paragraph_format.space_before = Pt(0)
    p0.paragraph_format.space_after = Pt(0)
    p0.paragraph_format.keep_with_next = True
    _style_run(p0.add_run(_clean_text(title, "可视化图谱")), size=9.0, bold=True, color=_NAVY)

    # Image body row
    r1 = tbl.rows[1]
    r1._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    c1 = r1.cells[0]
    c1.width = Cm(17.4)
    _set_shading(c1, "FFFFFF")
    _set_margins(c1, top=80, bottom=80, left=80, right=80)
    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p1.paragraph_format.space_before = Pt(0)
    p1.paragraph_format.space_after = Pt(3 if caption_note else 0)
    p1.add_run().add_picture(io.BytesIO(png_bytes), width=Cm(width_cm))

    if caption_note:
        pn = c1.add_paragraph()
        pn.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pn.paragraph_format.space_before = Pt(0)
        pn.paragraph_format.space_after = Pt(0)
        _style_run(pn.add_run(_clean_text(caption_note, "")), size=7.8, color=_MUTED)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(5)


# --------------------------------------------------------------------------- #
# Page 1: Full-Bleed Hardcover Book-Style Cover (Locked to Strictly 1 A4 Page)
# Page 2: Executive Summary (KPI Strip + 2x2 Verdict Cards + Structured Directory)
# --------------------------------------------------------------------------- #

def _set_table_exact_width(table, total_dxa: int, col_widths_dxa: Sequence[int]) -> None:
    """Lock both tblW and tblGrid in dxa so Word/WPS/LibreOffice never auto-shift widths."""
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.insert(0, tbl_w)
    tbl_w.set(qn("w:w"), str(total_dxa))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_grid = table._tbl.tblGrid
    if tbl_grid is not None:
        for gc, w_dxa in zip(tbl_grid.findall(qn("w:gridCol")), col_widths_dxa):
            gc.set(qn("w:w"), str(w_dxa))


def _lock_row_exact_height(row, height_dxa: int) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:cantSplit"))
    tr_h = OxmlElement("w:trHeight")
    tr_h.set(qn("w:val"), str(height_dxa))
    tr_h.set(qn("w:hRule"), "exact")
    tr_pr.append(tr_h)


def _fill_blank_cover_cell(cell, bg_hex: str, *, width_cm: float) -> None:
    cell.width = Cm(width_cm)
    _set_shading(cell, bg_hex)
    _set_margins(cell, top=0, bottom=0, left=0, right=0)
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = Pt(1)
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    _style_run(p.add_run(""), size=1.0, color=bg_hex)


def _add_p_left_accent(paragraph, color_hex: str, sz: int = 36, space_pt: int = 16) -> None:
    """Attach a crisp left accent border to a paragraph (merges seamlessly across adjacent lines)."""
    p_pr = paragraph._p.get_or_add_pPr()
    for old in p_pr.findall(qn("w:pBdr")):
        p_pr.remove(old)
    p_bdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="{space_pt}" w:color="{color_hex}"/>'
        '</w:pBdr>'
    )
    after_bdr = {
        qn("w:shd"), qn("w:tabs"), qn("w:suppressAutoHyphens"), qn("w:kinsoku"),
        qn("w:wordWrap"), qn("w:overflowPunct"), qn("w:topLinePunct"), qn("w:autoSpaceDE"),
        qn("w:autoSpaceDN"), qn("w:bidi"), qn("w:adjustRightInd"), qn("w:snapToGrid"),
        qn("w:spacing"), qn("w:ind"), qn("w:contextualSpacing"), qn("w:mirrorIndents"),
        qn("w:suppressOverlap"), qn("w:jc"), qn("w:textDirection"), qn("w:textAlignment"),
        qn("w:textboxTightWrap"), qn("w:outlineLvl"), qn("w:divId"), qn("w:cnfStyle"), qn("w:rPr"),
    }
    for idx, child in enumerate(list(p_pr)):
        if child.tag in after_bdr:
            p_pr.insert(idx, p_bdr)
            return
    p_pr.append(p_bdr)


def _attach_full_bleed_page_bg(paragraph, bg_png_bytes: bytes) -> None:
    """Attach a behind-text full-bleed A4 (21.0x29.7cm) floating background anchored to page (0,0).

    Because the background uses wp:anchor with behindDoc=1 and wrapNone, it consumes ZERO flow
    height and can NEVER trigger a page break in MS Word, WPS Office, Pages, or LibreOffice.
    """
    run = paragraph.add_run()
    run.add_picture(io.BytesIO(bg_png_bytes), width=Cm(21.0), height=Cm(29.7))
    drawing = run._r.find(qn("w:drawing"))
    if drawing is None:
        return
    inline = drawing.find(qn("wp:inline"))
    if inline is None:
        return

    extent = inline.find(qn("wp:extent"))
    doc_pr = inline.find(qn("wp:docPr"))
    c_nv = inline.find(qn("wp:cNvGraphicFramePr"))
    graphic = inline.find(qn("a:graphic"))

    anchor = parse_xml(
        f'<wp:anchor {nsdecls("wp")} '
        'distT="0" distB="0" distL="0" distR="0" '
        'simplePos="0" relativeHeight="0" '
        'behindDoc="1" locked="0" layoutInCell="0" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
        '<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        '</wp:anchor>'
    )
    if extent is not None:
        extent.set("cx", "7560000")   # 21.0 cm exact in EMU
        extent.set("cy", "10692000")  # 29.7 cm exact in EMU
        anchor.append(extent)
    anchor.append(parse_xml(f'<wp:effectExtent {nsdecls("wp")} l="0" t="0" r="0" b="0"/>'))
    anchor.append(parse_xml(f'<wp:wrapNone {nsdecls("wp")}/>'))
    if doc_pr is not None:
        doc_pr.set("name", "BookCoverBackground")
        anchor.append(doc_pr)
    if c_nv is not None:
        anchor.append(c_nv)
    if graphic is not None:
        anchor.append(graphic)

    drawing.remove(inline)
    drawing.append(anchor)


def _add_cover_page(
    doc: docx.Document,
    *,
    subject_name: str,
    search_mode: bool,
    dry_run: bool,
    gen_date: str,
    role_label: str,
    opp_on: bool,
    deep_on: bool,
    cover_bg_png: Optional[bytes] = None,
    cover_tag: str = "",
    sub_title: str = "",
    pillars: Optional[Sequence[str]] = None,
) -> None:
    """Render a full-bleed book-style cover using behind-text page artwork + compact foreground flow.

    Foreground flow height is ~21.5 cm inside 26.1 cm usable height (4.6 cm safety buffer!), making
    accidental spillover onto Page 2 mathematically impossible across MS Word, WPS, Pages & LibreOffice.
    """
    # 1. Top series eyebrow (also hosts the 0-flow-height behind-text full-bleed book background)
    p_en = doc.add_paragraph()
    p_en.paragraph_format.space_before = Pt(4)
    p_en.paragraph_format.space_after = Pt(4)
    if cover_bg_png:
        _attach_full_bleed_page_bg(p_en, cover_bg_png)
    _style_run(p_en.add_run("RESEARCH & DECISION REPORT  ·  PUBLIC BIDDING INTELLIGENCE"), size=8.6, color="86A9D2")

    p_cat = doc.add_paragraph()
    p_cat.paragraph_format.space_before = Pt(0)
    p_cat.paragraph_format.space_after = Pt(0)
    tag_text = _clean_text(cover_tag, "招投标商机挖掘与合规取证 · 专项决策报告")
    _style_run(p_cat.add_run(tag_text), size=11.5, bold=True, color=_COVER_GOLD_LIGHT)

    # 2. Center-left book title stage (generous top breathing space, aligned flush on 2.4 cm axis)
    p_rule = doc.add_paragraph()
    p_rule.paragraph_format.space_before = Pt(126)
    p_rule.paragraph_format.space_after = Pt(14)
    _style_run(p_rule.add_run("━━━━━━━━"), size=10.5, bold=True, color=_COVER_GOLD)

    p_main = doc.add_paragraph()
    p_main.paragraph_format.space_before = Pt(0)
    p_main.paragraph_format.space_after = Pt(12)
    p_main.paragraph_format.line_spacing = 1.2
    title_sz = 27.5 if len(subject_name) <= 15 else (23.5 if len(subject_name) <= 22 else 19.5)
    _style_run(p_main.add_run(subject_name), size=title_sz, bold=True, color="FFFFFF")

    sub_title_txt = _clean_text(
        sub_title,
        "招投标市场机会研判与交易取证专报" if search_mode else "招投标商机研判与合规取证专报",
    )
    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_before = Pt(0)
    p_sub.paragraph_format.space_after = Pt(16)
    _style_run(p_sub.add_run(sub_title_txt), size=16.5, bold=True, color="D6E7FA")

    if pillars is not None:
        pillars_list = [str(x).strip() for x in pillars if str(x).strip()]
    else:
        pillars_list = ["招中标双视角画像"] if not search_mode else ["市场标讯格局拆解"]
        if opp_on:
            pillars_list.append("采购记录核查")
        pillars_list.append("深度股权与合规取证" if deep_on else "标讯规律与风险初筛")
    p_pil = doc.add_paragraph()
    p_pil.paragraph_format.space_before = Pt(0)
    p_pil.paragraph_format.space_after = Pt(8)
    _style_run(p_pil.add_run("   ｜   ".join(pillars_list)), size=10.5, bold=True, color=_COVER_GOLD_LIGHT)

    p_role = doc.add_paragraph()
    p_role.paragraph_format.space_before = Pt(0)
    p_role.paragraph_format.space_after = Pt(0)
    _style_run(p_role.add_run(f"主体定位：{role_label}"), size=10.0, color="94B6DA")

    # 3. Clean vertical breathing gap placing colophon squarely inside the lower navy band (y >= 18.5cm)
    # Adapts smoothly when long company names wrap so total height ALWAYS stays <= 24.0cm (< 26.1cm box)
    gap_pt = 160 if len(subject_name) <= 15 else (122 if len(subject_name) <= 28 else 92)
    p_gap = doc.add_paragraph()
    p_gap.paragraph_format.space_before = Pt(gap_pt)
    p_gap.paragraph_format.space_after = Pt(0)
    p_gap.paragraph_format.line_spacing = Pt(1)
    p_gap.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY

    # 4. Transparent borderless 2-column colophon (3.0 + 13.2 = 16.2 cm = 9185 dxa)
    status_lbl = "离线样例演练数据" if dry_run else "真实公开招投标及企业公示数据实采"
    colophon_rows = [
        ("分析主体", subject_name),
        ("主体定位", role_label),
        ("数据形态", status_lbl),
        ("报告日期", gen_date),
    ]
    ftbl = doc.add_table(rows=len(colophon_rows), cols=2)
    ftbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    ftbl.autofit = False
    _set_table_exact_width(ftbl, 9185, (1701, 7484))
    _insert_tbl_borders(
        ftbl._tbl.tblPr,
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="1C385E"/>'
        '<w:left w:val="none"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="1C385E"/>'
        '<w:right w:val="none"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="1C385E"/>'
        '<w:insideV w:val="none"/>'
        '</w:tblBorders>',
    )
    for idx, (lk, lv) in enumerate(colophon_rows):
        row = ftbl.rows[idx]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        c0, c1 = row.cells[0], row.cells[1]
        c0.width = Cm(3.0)
        c1.width = Cm(13.2)
        _set_margins(c0, top=80, bottom=80, left=0, right=60)
        _set_margins(c1, top=80, bottom=80, left=40, right=0)
        c0.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        c1.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_before = Pt(0)
        p0.paragraph_format.space_after = Pt(0)
        _style_run(p0.add_run(lk), size=9.4, bold=True, color="8FB2D9")
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_before = Pt(0)
        p1.paragraph_format.space_after = Pt(0)
        _style_run(
            p1.add_run(_clean_text(lv, "-")),
            size=9.8 if idx == 0 else 9.4,
            bold=(idx == 0),
            color="FFFFFF" if idx == 0 else "DCE8F6",
        )

    p_foot = doc.add_paragraph()
    p_foot.paragraph_format.space_before = Pt(12)
    p_foot.paragraph_format.space_after = Pt(0)
    _style_run(
        p_foot.add_run("本报告基于公开招投标与企业公示信息整理，仅供商务机会评估、投标决策与合规初筛参考。"),
        size=8.1,
        color="6D8FB8",
    )


def _add_data_insights_block(doc: docx.Document, payload: Optional[Mapping[str, Any]]) -> bool:
    """Render unified executive-grade 2-tier 「数据洞察」 cards directly on Page 2."""
    if not isinstance(payload, Mapping):
        return False
    try:
        from data_insights_engine import build_data_insights, tokenize_insight_sentence
        from report_layout_flow import render_docx_data_insights_section
    except Exception:
        return False
    items = build_data_insights(payload)
    if not items:
        return False
    created = render_docx_data_insights_section(
        doc,
        items,
        tokenizer=tokenize_insight_sentence,
        compact=True,
        heading_space_before_pt=5.0,
    )
    return bool(created)


def _add_executive_summary_page(
    doc: docx.Document,
    *,
    subject_name: str,
    role_label: str,
    kpis: Mapping[str, Any],
    fk: Mapping[str, Any],
    opp_on: bool,
    deep_on: bool,
    valid_pot_n: int,
    distorted_pot_n: int,
    active_pur_n: int,
    expired_pur_n: int,
    exec_cards: Sequence[Mapping[str, str]],
    data_scope_short: str,
    toc_titles: Sequence[str],
    payload: Optional[Mapping[str, Any]] = None,
) -> None:
    """Render Page 2 Executive Summary: KPI strip + One-Sentence Data Insights + structured directory."""
    _ = (exec_cards, data_scope_short)
    _add_section_heading(
        doc,
        "报告总览与导览",
        "提炼主要统计指标、一句式数据洞察与全报告章节导览，便于投委会与业务团队快速把握全貌。",
    )

    # 1. 4-Column KPI Strip (4 x 4.35 cm = 17.4 cm)
    if opp_on:
        kpi3_lbl = "有效复购 / 在期直采"
        kpi3_val = f"{valid_pot_n} / {active_pur_n} 条"
        kpi3_hint = f"排除异常 {distorted_pot_n} · 过期 {expired_pur_n} 条"
    elif deep_on:
        kpi3_lbl = "长期中标 / 穿透主体"
        kpi3_val = f"{fk.get('repeat_winner_pairs', 0)} 组 / {fk.get('probed_entities', 0)} 家"
        kpi3_hint = f"同标/关联疑点 {fk.get('collusion_clues', 0)} 条"
    else:
        kpi3_lbl = "长期中标 / 铁三角"
        kpi3_val = f"{fk.get('repeat_winner_pairs', 0)} / {fk.get('triangle_bindings', 0)} 组"
        kpi3_hint = f"结构异常 {fk.get('structural_anomalies', 0)} 条"

    kpi_tiles = [
        ("当前命中明细", f"{kpis.get('notice_count', 0)} 条", f"含公告与拟建项目 {kpis.get('planned_count', 0)} 项"),
        ("样本披露金额", _clean_text(kpis.get("visible_amount_display"), "-"), f"明确披露金额 {kpis.get('amount_disclosed_count', 0)} 条"),
        (kpi3_lbl, kpi3_val, kpi3_hint),
        ("采购方 / 覆盖省区", f"{kpis.get('buyer_count', 0)} 家 / {kpis.get('region_count', 0)} 类", "基于本次样本聚合统计"),
    ]
    ktbl = doc.add_table(rows=1, cols=4)
    ktbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    ktbl.autofit = False
    _set_box_borders(ktbl, border_color="CBD5E1", sz=6)
    krow = ktbl.rows[0]
    krow._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for idx, (lbl, val, hint) in enumerate(kpi_tiles):
        c = krow.cells[idx]
        c.width = Cm(4.35)
        _set_shading(c, _PANEL_BG)
        _set_margins(c, top=85, bottom=85, left=90, right=85)
        pl = c.paragraphs[0]
        pl.paragraph_format.space_before = Pt(0)
        pl.paragraph_format.space_after = Pt(2)
        _style_run(pl.add_run(lbl), size=8.0, bold=True, color=_MUTED)
        pv = c.add_paragraph()
        pv.paragraph_format.space_before = Pt(0)
        pv.paragraph_format.space_after = Pt(2)
        _style_run(pv.add_run(val), size=11.5, bold=True, color=_NAVY)
        ph = c.add_paragraph()
        ph.paragraph_format.space_before = Pt(0)
        ph.paragraph_format.space_after = Pt(0)
        _style_run(ph.add_run(hint), size=7.4, color=_MUTED)

    sp2 = doc.add_paragraph()
    sp2.paragraph_format.space_before = Pt(0)
    sp2.paragraph_format.space_after = Pt(6)

    # 2. Colored One-Sentence 「数据洞察」 (strictly replacing redundant prose executive summary cards)
    _add_data_insights_block(doc, payload)

    sp3 = doc.add_paragraph()
    sp3.paragraph_format.space_before = Pt(0)
    sp3.paragraph_format.space_after = Pt(8)

    # 3. Clean 2-Column Chapter Directory (目录导览)
    p_toc = doc.add_paragraph()
    p_toc.paragraph_format.space_before = Pt(2)
    p_toc.paragraph_format.space_after = Pt(5)
    p_toc.paragraph_format.keep_with_next = True
    _style_run(p_toc.add_run("报告章节目录"), size=10.8, bold=True, color=_NAVY)

    labeled_toc: List[str] = []
    chap_i = 0
    for t in toc_titles[:12]:
        if str(t).startswith("附录"):
            labeled_toc.append(str(t))
        else:
            lbl_num = _CN_NUMS[chap_i] if chap_i < len(_CN_NUMS) else str(chap_i + 1)
            labeled_toc.append(f"{lbl_num}、{t}")
            chap_i += 1
    half = (len(labeled_toc) + 1) // 2
    toc_tbl = doc.add_table(rows=half, cols=2)
    toc_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    toc_tbl.autofit = False
    _set_table_borders(toc_tbl, inner_color="E2E8F0")
    for r_i in range(half):
        row = toc_tbl.rows[r_i]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        bg = _PANEL_BG if r_i % 2 == 0 else "FFFFFF"
        for col_i, item_idx in enumerate((r_i, r_i + half)):
            c = row.cells[col_i]
            c.width = Cm(8.7)
            _set_shading(c, bg)
            _set_margins(c, top=65, bottom=65, left=105, right=95)
            p = c.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            if item_idx < len(labeled_toc):
                _style_run(p.add_run(labeled_toc[item_idx]), size=8.8, bold=True, color=_NAVY)
            else:
                _style_run(p.add_run(""), size=8.8, color=_MUTED)

    sp4 = doc.add_paragraph()
    sp4.paragraph_format.space_before = Pt(6)
    sp4.paragraph_format.space_after = Pt(0)
    _style_run(sp4.add_run("阅读提示："), size=8.3, bold=True, color=_NAVY)
    _style_run(
        sp4.add_run(
            f"本专报针对「{subject_name}」（{role_label}）编撰，完整保留全部高清趋势/分布/关联图谱与结论高亮，支持直接批注修订、投委会会审签批及引用至投标策略方案。"
        ),
        size=8.3,
        color=_MUTED,
    )

    # Clean page break so Section 1 opens cleanly on Page 3
    doc.add_page_break()


def _fmt_top_items(items: Sequence[Mapping[str, Any]], *, limit: int = 5) -> str:
    parts: List[str] = []
    for it in list(items or [])[:limit]:
        nm = _clean_text(it.get("name"), "")
        if not nm:
            continue
        cnt = _clean_text(it.get("count_display") or it.get("count"), "")
        sh = _clean_text(it.get("share_display"), "")
        if cnt and sh and sh != "-":
            parts.append(f"{nm}（{cnt} 项 / {sh}）")
        elif cnt:
            parts.append(f"{nm}（{cnt} 项）")
        else:
            parts.append(nm)
    return "；".join(parts) if parts else "-"


def _build_portrait_rows(prof: Mapping[str, Any]) -> List[List[str]]:
    rows: List[List[str]] = []
    role_pos = _clean_text(prof.get("role_positioning"), "-")
    tags = _clean_text(prof.get("tags"), "-")
    rows.append(["角色定位与画像标签", f"{role_pos}" + (f"（标签：{tags}）" if tags != "-" else "")])
    for tile in list(prof.get("kpi_tiles") or [])[:4]:
        lbl = _clean_text(tile.get("label"), "-")
        val = _clean_text(tile.get("value"), "-")
        sub = _clean_text(tile.get("sub"), "")
        badge = _clean_text(tile.get("badge"), "")
        extra = " · ".join(x for x in (sub, badge) if x and x != "-")
        rows.append([lbl, f"{val}" + (f"（{extra}）" if extra else "")])
    top_sub = _fmt_top_items(prof.get("top_subjects") or [], limit=5)
    if top_sub != "-":
        rows.append(["核心标的 Top 5", top_sub])
    top_area = _fmt_top_items(prof.get("top_areas") or [], limit=5)
    if top_area != "-":
        rows.append(["核心分布区域 Top 5", top_area])
    top_amt = _fmt_top_items(prof.get("top_amounts") or [], limit=5)
    if top_amt != "-":
        rows.append(["金额区间分布", top_amt])
    return rows


def build_bidding_docx(
    payload: Mapping[str, Any],
    output_path: str | pathlib.Path,
    *,
    cockpit_html: Optional[str] = None,
) -> pathlib.Path:
    """Build Bid-Decision, Opportunity Strategy & Compliance Review Word document (.docx) with Cover & Charts."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    dry_run = bool(ds.get("dry_run"))
    search_mode = bool(ds.get("search_mode"))
    model = core.get("bidding_opportunities") or build_bidding_opportunity_model(
        payload, search_mode=search_mode, dry_run=dry_run
    )

    subject_name = _clean_text(
        model.get("subject_name")
        or (payload.get("subject") or {}).get("enterprise")
        or (payload.get("subject") or {}).get("match_raw")
        or "招投标市场",
        "招投标市场",
    )
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    kpis = model.get("kpis") or {}
    enabled = model.get("enabled_modules") or ds.get("enabled_modules") or {}
    potentials: List[Dict[str, Any]] = list(model.get("potential_opportunities") or [])
    purchases: List[Dict[str, Any]] = list(model.get("purchase_leads") or [])
    planned: List[Dict[str, Any]] = list(model.get("planned_projects") or [])
    notices: List[Dict[str, Any]] = list(model.get("notice_records") or [])
    buyers: List[Dict[str, Any]] = list(model.get("buyer_summary") or [])
    derived_kws: List[str] = list(model.get("derived_product_keywords") or [])
    caliber_formal: Mapping[str, Any] = model.get("caliber_formal") or {}
    hygiene: Mapping[str, Any] = model.get("data_hygiene") or ds.get("data_hygiene") or {}
    dual_profiles: Mapping[str, Any] = model.get("dual_profiles") or core.get("bidding_profiles") or {}
    tender_prof: Mapping[str, Any] = dual_profiles.get("tender_profile") or {}
    win_prof: Mapping[str, Any] = dual_profiles.get("win_profile") or {}
    has_portraits = bool(tender_prof.get("has_data") or win_prof.get("has_data"))

    pot_on = bool(enabled.get("potential_enabled", enabled.get("opportunities_enabled", True)))
    pur_on = bool(enabled.get("purchase_enabled", enabled.get("opportunities_enabled", True)))
    opp_on = bool(enabled.get("opportunities_enabled", pot_on or pur_on))
    deep_on = bool(enabled.get("deep_probe_enabled", True))
    ai_opp: Mapping[str, Any] = model.get("ai_opportunity_analysis") or {}
    forensics: Mapping[str, Any] = model.get("forensics") or {}
    fk: Mapping[str, Any] = forensics.get("summary_kpis") or {}

    valid_potentials = [p for p in potentials if not p.get("is_distorted")]
    distorted_potentials = [p for p in potentials if p.get("is_distorted")]
    active_purchases = [r for r in purchases if not r.get("is_expired")]
    expired_purchases = [r for r in purchases if r.get("is_expired")]

    # Extract & batch-rasterize all offline SVGs + full-bleed A4 book cover artwork in ONE Playwright pass
    html_src = cockpit_html if cockpit_html is not None else render_cockpit_html(payload)
    extracted = _extract_labeled_svgs(html_src)
    raster_jobs: List[Tuple[str, str, int]] = [("_cover_bg", _build_cover_bg_svg(), 840)]
    if has_portraits and tender_prof.get("has_data") and extracted["tender_trend"]:
        k, _, svg, w = extracted["tender_trend"]
        raster_jobs.append((k, svg, w))
    if has_portraits and win_prof.get("has_data") and extracted["win_trend"]:
        k, _, svg, w = extracted["win_trend"]
        raster_jobs.append((k, svg, w))
    for k, _, svg, w in extracted["echarts"]:
        raster_jobs.append((k, svg, w))
    if extracted["forensic_network"]:
        k, _, svg, w = extracted["forensic_network"]
        raster_jobs.append((k, svg, w))

    png_by_key = _rasterize_svgs_to_png_bytes(raster_jobs) if raster_jobs else {}

    # Build executive summary cards (exact same logic as PDF cover)
    exec_cards = _build_executive_summary_cards(
        payload,
        model,
        dual_profiles,
        forensics,
        opp_on=opp_on,
        deep_on=deep_on,
    )

    scen_mode = resolve_scenario_mode(payload)
    meta = get_scenario_meta(scen_mode)

    # Pre-compute dynamic TOC titles for Page 2 Directory (strictly aligned with final V3 Word chapters)
    toc_titles: List[str] = ["核心量化概览"]
    if has_portraits:
        toc_titles.append("招标与中标双视角画像")
    if extracted["echarts"]:
        toc_titles.append("可视化分布与趋势图谱")
    if opp_on:
        toc_titles.append("周期复购与潜在商机")
    toc_titles.append("深度取证与合规核查")
    toc_titles.append("采购方聚类与标讯明细")
    toc_titles.append("会审行动核查清单")
    toc_titles.append("附录一：口径与边界")
    toc_titles.append("附录二：指标口径与专业术语注释")

    doc = docx.Document()
    # Section 1: Dedicated Book Cover page (safe standard margins + full-bleed behind-text A4 artwork -> ZERO page spill!)
    sec_cover = doc.sections[0]
    sec_cover.page_width = Cm(21.0)
    sec_cover.page_height = Cm(29.7)
    sec_cover.top_margin = Cm(1.8)
    sec_cover.bottom_margin = Cm(1.8)
    sec_cover.left_margin = Cm(2.4)
    sec_cover.right_margin = Cm(2.4)
    sec_cover.header_distance = Cm(0.8)
    sec_cover.footer_distance = Cm(0.8)

    role_label = _clean_text(
        dual_profiles.get("dual_role_type"),
        "招投标市场机会全景检索" if search_mode else "招投标主体分析",
    )
    data_scope_text = _clean_text(caliber_formal.get("data_scope") or model.get("methodology_note"), "-")

    cover_pillars = (
        ["招中标双视角画像", "深度股权与合规取证", "疑似围串标专项核查"]
        if scen_mode == "compliance"
        else None
    )
    # Dedicated Page-1 Full-Bleed Book Cover (0-flow-height page background + ~21.5cm compact foreground flow)
    _add_cover_page(
        doc,
        subject_name=subject_name,
        search_mode=search_mode,
        dry_run=dry_run,
        gen_date=gen_date,
        role_label=role_label,
        opp_on=opp_on,
        deep_on=deep_on,
        cover_bg_png=png_by_key.get("_cover_bg"),
        cover_tag=meta["cover_tag"],
        sub_title=meta["docx_prefix"],
        pillars=cover_pillars,
    )

    # Section 2: Body pages (Pages 2+) with standard 1.8 cm institutional margins & running header/footer
    sec_body = doc.add_section(WD_SECTION.NEW_PAGE)
    sec_break_p = doc.paragraphs[-1]
    sec_break_p.paragraph_format.space_before = Pt(0)
    sec_break_p.paragraph_format.space_after = Pt(0)
    sec_break_p.paragraph_format.line_spacing = Pt(1)
    sec_break_p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY

    sec_body.page_width = Cm(21.0)
    sec_body.page_height = Cm(29.7)
    sec_body.top_margin = Cm(1.8)
    sec_body.bottom_margin = Cm(1.8)
    sec_body.left_margin = Cm(1.8)
    sec_body.right_margin = Cm(1.8)
    sec_body.header_distance = Cm(0.9)
    sec_body.footer_distance = Cm(0.9)
    sec_body.different_first_page_header_footer = False
    sec_body.header.is_linked_to_previous = False
    sec_body.footer.is_linked_to_previous = False

    hdr_p = sec_body.header.paragraphs[0]
    hdr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _style_run(hdr_p.add_run(f"{meta['docx_prefix']} · {subject_name}"), size=8.0, color=_MUTED)

    ftr_p = sec_body.footer.paragraphs[0]
    ftr_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _style_run(
        ftr_p.add_run(f"公开招投标与合规研判专报 ｜ {subject_name} ｜ 生成日期：{gen_date}"),
        size=7.8,
        color=_MUTED,
    )

    _add_executive_summary_page(
        doc,
        subject_name=subject_name,
        role_label=role_label,
        kpis=kpis,
        fk=fk,
        opp_on=opp_on,
        deep_on=deep_on,
        valid_pot_n=len(valid_potentials),
        distorted_pot_n=len(distorted_potentials),
        active_pur_n=len(active_purchases),
        expired_pur_n=len(expired_purchases),
        exec_cards=exec_cards,
        data_scope_short=data_scope_text,
        toc_titles=toc_titles,
        payload=payload,
    )

    sec_idx = 0
    fig_idx = 0

    def _sec(title: str, subtitle: str = "") -> None:
        nonlocal sec_idx
        num = _CN_NUMS[sec_idx] if sec_idx < len(_CN_NUMS) else str(sec_idx + 1)
        sec_idx += 1
        _add_section_heading(doc, f"{num}、{title}", subtitle)

    def _next_fig_title(label: str) -> str:
        nonlocal fig_idx
        fig_idx += 1
        return f"图 {fig_idx}：{label}"

    # Section 1: 核心量化概览（机构级阅读动线：先呈统计基准与核心结论，口径与边界归入文末附录）
    _sec("核心量化概览", "先呈核心量化指标基线与关键业务分布，口径范围与专业术语详见文末附录。")
    cal_rows = [
        ["数据范围", caliber_formal.get("data_scope") or model.get("methodology_note") or "-"],
        ["参考依据", caliber_formal.get("reference_basis") or "公开招投标与企业采购公示平台数据。"],
    ]
    _attn_val = str(caliber_formal.get("attention_text") or (payload.get("caliber") or {}).get("limit") or "").strip()
    if _attn_val and _attn_val not in ("-", "无", "暂无"):
        cal_rows.append(["需要注意的点", _attn_val])

    kpi_pairs: List[Tuple[str, str]] = [
        ("命中招投标公告明细", f"{kpis.get('notice_count', 0)} 条"),
        ("拟建审批前置项目", f"{kpis.get('planned_count', 0)} 项"),
        ("样本披露金额合计", f"{kpis.get('visible_amount_display', '-')}（{kpis.get('amount_disclosed_count', 0)} 条披露）"),
        ("活跃采购方 / 覆盖区域", f"{kpis.get('buyer_count', 0)} 家采购方 ｜ {kpis.get('region_count', 0)} 个区域类目"),
    ]
    if pot_on:
        kpi_pairs.append(("定期复购潜在商机", f"有效 {len(valid_potentials)} 条（排除异常 {len(distorted_potentials)} 条）"))
    if pur_on:
        kpi_pairs.append(("企业自主直采线索", f"在期 {len(active_purchases)} 条（隔离过期 {len(expired_purchases)} 条）"))
    if deep_on:
        kpi_pairs.append(("长期中标 / 穿透主体", f"连中配对 {fk.get('repeat_winner_pairs', 0)} 组 ｜ 穿透主体 {fk.get('probed_entities', 0)} 家"))
        kpi_pairs.append(("合规关联与串标疑点", f"招中标关联 {fk.get('buyer_winner_links', 0)} 条 ｜ 同标/合规疑点 {fk.get('collusion_clues', 0)} 条"))
    else:
        kpi_pairs.append(("长期中标与铁三角", f"连中配对 {fk.get('repeat_winner_pairs', 0)} 组 ｜ 铁三角 {fk.get('triangle_bindings', 0)} 组"))
        kpi_pairs.append(("结构与时序异常线索", f"{fk.get('structural_anomalies', 0)} 条"))

    kpi_grid_rows: List[List[str]] = []
    for i in range(0, len(kpi_pairs), 2):
        k1, v1 = kpi_pairs[i]
        k2, v2 = kpi_pairs[i + 1] if i + 1 < len(kpi_pairs) else ("-", "-")
        kpi_grid_rows.append([k1, v1, k2, v2])
    _add_styled_table(
        doc,
        ["核心量化指标", "统计结果", "核心量化指标", "统计结果"],
        kpi_grid_rows,
        [3.6, 5.1, 3.6, 5.1],
        bold_first_col=True,
        highlight_cols={1, 3},
    )

    # (数据问题发现以及处理方式 omitted from Word report per institutional appendix spec; retained in Excel & data.json)
    _ = hygiene

    # Section 3: 招标画像与中标画像双视角拆解（含双侧年度趋势图）
    if has_portraits:
        _sec("招标画像与中标画像双视角拆解", "左侧剖析甲方采购发包节奏、标的与预算，右侧拆解乙方交付能力、区域版图与大客户结构。")
        if dual_profiles.get("dual_role_summary"):
            p_dp = doc.add_paragraph()
            p_dp.paragraph_format.space_before = Pt(0)
            p_dp.paragraph_format.space_after = Pt(5)
            _style_run(p_dp.add_run("双视角角色平衡："), size=9.0, bold=True, color=_NAVY)
            _add_highlighted_runs(p_dp, dual_profiles["dual_role_summary"], base_size=9.0, base_color=_SLATE)

        if tender_prof.get("has_data"):
            _add_sub_heading(doc, f"（一）招标画像（采购甲方视角 · {_clean_text(tender_prof.get('role_positioning'), '招标主体')}）")
            if tender_prof.get("summary"):
                pt_p = doc.add_paragraph()
                pt_p.paragraph_format.space_before = Pt(0)
                pt_p.paragraph_format.space_after = Pt(4)
                _add_highlighted_runs(pt_p, tender_prof["summary"], base_size=8.9, base_color=_SLATE)
            _add_styled_table(
                doc,
                ["招标画像维度", "全量统计与结构特征"],
                _build_portrait_rows(tender_prof),
                [4.2, 13.2],
                highlight_cols={1},
            )
            if "tender_trend" in png_by_key:
                _add_figure_block(
                    doc,
                    _next_fig_title("招标画像 · 年度招标发包趋势与节奏"),
                    png_by_key["tender_trend"],
                    width_cm=13.2,
                    caption_note="数据来源：全量历史招标年度趋势统计（带 * 为截至当前的不完整年度，已剔除同比计算）。",
                )
            if tender_prof.get("action_takeaway"):
                _add_callout(
                    doc,
                    "甲方采购侧商务切入建议",
                    [str(tender_prof["action_takeaway"])],
                    bg_hex=_GREEN_BG,
                    border_hex=_UP,
                )

        if win_prof.get("has_data"):
            _add_sub_heading(doc, f"（二）中标画像（交付乙方视角 · {_clean_text(win_prof.get('role_positioning'), '中标主体')}）")
            if win_prof.get("summary"):
                pw_p = doc.add_paragraph()
                pw_p.paragraph_format.space_before = Pt(0)
                pw_p.paragraph_format.space_after = Pt(4)
                _add_highlighted_runs(pw_p, win_prof["summary"], base_size=8.9, base_color=_SLATE)
            _add_styled_table(
                doc,
                ["中标画像维度", "全量统计与交付特征"],
                _build_portrait_rows(win_prof),
                [4.2, 13.2],
                highlight_cols={1},
            )
            if "win_trend" in png_by_key:
                _add_figure_block(
                    doc,
                    _next_fig_title("中标画像 · 年度中标趋势与发标节奏"),
                    png_by_key["win_trend"],
                    width_cm=13.2,
                    caption_note="数据来源：全量历史中标年度趋势统计（带 * 为截至当前的不完整年度，已剔除同比计算）。",
                )
            if win_prof.get("action_takeaway"):
                _add_callout(
                    doc,
                    "乙方交付侧竞争对标与生态协同建议",
                    [str(win_prof["action_takeaway"])],
                    bg_hex=_LIGHT_BG,
                    border_hex=_ACCENT,
                )

    # Section 4: 可视化分布与年度趋势图谱（嵌入全部核心 ECharts 高清图）
    echarts_items = [item for item in extracted["echarts"] if item[0] in png_by_key]
    if echarts_items:
        _sec("可视化分布与年度趋势图谱", "基于同源统计与统一视觉口径，直观呈现标的集中度、区域格局、金额结构与年度走势。")
        for key, chart_title, _, _ in echarts_items:
            w_cm = 15.2 if ("构成" in chart_title or "饼" in chart_title) else 16.4
            _add_figure_block(
                doc,
                _next_fig_title(chart_title),
                png_by_key[key],
                width_cm=w_cm,
            )

    # Section 5: AI 潜在机会综合研判（严格受 opp_on 控制，关闭时彻底隐藏）
    if opp_on:
        _sec("复购周期与采购线索", "剔除周期估算依据不足和已经截止的项目，再按采购进度安排联系。")
        warn_lines = [f"• 异常记录说明：{w}" for w in (ai_opp.get("data_distortion_warnings") or [])[:4]]
        ai_lines: List[str] = []
        if ai_opp.get("executive_judgment"):
            ai_lines.append(str(ai_opp["executive_judgment"]))
        ai_lines.extend(warn_lines)
        if ai_lines:
            _add_callout(
                doc,
                "复购记录核查及跟进顺序",
                ai_lines,
                bg_hex=_LIGHT_BG,
                border_hex=_ACCENT,
            )

        prio_cards = [c for c in (ai_opp.get("priority_opportunities") or []) if isinstance(c, Mapping)]
        if prio_cards:
            _add_sub_heading(doc, f"（一）分级高优商机跟进卡（共 {len(prio_cards)} 项）")
            _add_styled_table(
                doc,
                ["优先级", "机会主题与目标对象", "信号来源 / 可信度", "需求动因与证据链", "跟进建议与风险提示"],
                [
                    [
                        c.get("优先级", "-"),
                        f"{_clean_text(c.get('机会主题'), '-')}\n对象：{_clean_text(c.get('目标对象'), '-')}",
                        f"{_clean_text(c.get('信号来源'), '-')}\n可信度：{_clean_text(c.get('可信度'), '-')}",
                        c.get("需求动因与证据链", "-"),
                        f"{_clean_text(c.get('AI 切入策略与建议'), '-')}\n提示：{_clean_text(c.get('风险与排雷提示'), '-')}",
                    ]
                    for c in prio_cards[:8]
                ],
                [1.8, 3.6, 2.8, 4.6, 4.6],
                highlight_cols={0, 3, 4},
            )

        if planned:
            _add_sub_heading(doc, f"（二）拟建审批前置项目窗口（领先招标 3–9 个月 · 展示前 {min(len(planned), 10)} 项）")
            _add_styled_table(
                doc,
                ["拟建项目名称", "建设地区", "审批/发布日", "审批摘要与待采设备线索"],
                [
                    [
                        p.get("title", "-"),
                        p.get("region", "-"),
                        p.get("approval_time") or p.get("publish_time") or "-",
                        (
                            f"设备线索：{_clean_text(p.get('devices'), '-')}"
                            if _clean_text(p.get("devices"), "-") != "-"
                            else __import__("docx_report_kit")._fit_complete_clauses(_clean_text(p.get("content"), "-"), max_chars=130, end_period=False)
                        ),
                    ]
                    for p in planned[:10]
                ],
                [5.4, 2.8, 2.4, 6.8],
                highlight_cols={3},
            )

        if pot_on:
            _add_sub_heading(
                doc,
                f"（三）可估算复购周期的采购方（有效 {len(valid_potentials)} 条 ｜ 已排除异常 {len(distorted_potentials)} 条）",
            )
            _add_styled_table(
                doc,
                ["采购甲方", "复购标的", "采购周期", "推算下次窗口", "最近金额", "可信度与复核提示"],
                [
                    [
                        p.get("enterprise", "-"),
                        p.get("subject_matter", "-"),
                        p.get("cycle_label", "-"),
                        p.get("next_purchase_date", "-"),
                        p.get("latest_amount", "-"),
                        f"{_clean_text(p.get('credibility_level') or p.get('credibility'), '-')}"
                        + (f"；{_clean_text(p.get('anomaly_note'), '')}" if _clean_text(p.get("anomaly_note"), "-") != "-" else ""),
                    ]
                    for p in valid_potentials[:10]
                ],
                [3.8, 2.4, 2.4, 2.2, 2.2, 4.4],
                highlight_cols={3, 4, 5},
                empty_note="本次没有足够的采购记录可用于估计复购周期。",
            )

        if pur_on:
            kw_hint = f"（派生检索品目：{'、'.join(derived_kws)}）" if derived_kws else ""
            _add_sub_heading(doc, f"（四）在期有效企业自主直采需求{kw_hint}")
            if active_purchases:
                _add_styled_table(
                    doc,
                    ["直采需求标题", "采购产品", "需求数量", "截止日期 / 状态"],
                    [
                        [r.get("title", "-"), r.get("products", "-"), r.get("quantity", "-"), r.get("end_date", "-")]
                        for r in active_purchases[:10]
                    ],
                    [6.6, 4.4, 3.2, 3.2],
                    highlight_cols={3},
                )
            else:
                p_pur = doc.add_paragraph()
                p_pur.paragraph_format.space_before = Pt(0)
                p_pur.paragraph_format.space_after = Pt(5)
                msg = (
                    f"• 检索返回的 {len(expired_purchases)} 条直采线索均已超过报名截止日，已全部从活跃商机池剥离，仅作历史需求品目参考。"
                    if expired_purchases
                    else "• 本次检索暂未命中在期有效的企业自主直采公告。"
                )
                _add_highlighted_runs(p_pur, msg, base_size=8.8, base_color=_MUTED)

    # Section 6: 深度取证（含关联网络图谱）
    f_title = (
        "深度取证：长期多次中标、股权关联与合规核查"
        if deep_on
        else "深度取证：长期多次中标、铁三角绑定与时序结构核查"
    )
    _sec(f_title, str(forensics.get("methodology") or "基于公开标讯与穿透证据链开展客观合规初筛，供法务与审计结合原件核验。"))
    if "forensic_network" in png_by_key:
        _add_figure_block(
            doc,
            _next_fig_title("招中标主体关系与疑似关联网络图谱"),
            png_by_key["forensic_network"],
            width_cm=16.4,
            caption_note="图例说明：蓝线代表多次中标黏性，红虚线代表股权/人员关联，橙弧代表同行同标疑似关联（须结合原件核验）。",
        )

    rep_winners = list(forensics.get("repeat_winners") or [])
    co_pairs = list(forensics.get("co_bidding_pairs") or [])
    triangles = list(forensics.get("agent_triangles") or [])
    struct_anoms = list(forensics.get("structural_anomalies") or [])

    if rep_winners:
        _add_sub_heading(doc, f"（一）长期多次中标黏性配对（共 {len(rep_winners)} 组，最长连中 {fk.get('max_consecutive_years', 0)} 年）")
        _add_styled_table(
            doc,
            ["采购方", "中标方", "中标次数", "跨度年份", "累计披露金额", "黏性特征"],
            [
                [
                    r.get("buyer", "-"),
                    r.get("winner", "-"),
                    f"{r.get('win_count', 0)} 次",
                    r.get("years_span", "-"),
                    r.get("total_amount_display", "-"),
                    r.get("pattern_note") or r.get("note") or "-",
                ]
                for r in rep_winners[:10]
            ],
            [4.0, 4.0, 1.8, 2.2, 2.6, 2.8],
            highlight_cols={2, 4},
        )

    if co_pairs:
        _add_sub_heading(doc, f"（二）同标共同中标 / 候选人高频配对（展示前 {min(len(co_pairs), 8)} 组）")
        _add_styled_table(
            doc,
            ["主体 A", "主体 B", "同标次数", "共同采购方", "代表项目标题"],
            [
                [
                    cp.get("entity_a", "-"),
                    cp.get("entity_b", "-"),
                    f"{cp.get('co_projects', 0)} 次",
                    cp.get("shared_buyers", "-"),
                    cp.get("sample_titles", "-"),
                ]
                for cp in co_pairs[:8]
            ],
            [3.6, 3.6, 1.8, 3.6, 4.8],
            highlight_cols={2},
        )

    if deep_on:
        bw_links = list(forensics.get("buyer_winner_links") or [])
        coll_clues = list(forensics.get("collusion_clues") or [])
        combined_l4: List[List[str]] = []
        for lk in bw_links[:8]:
            combined_l4.append([
                f"{_clean_text(lk.get('buyer') or lk.get('entity_a'), '-')} / {_clean_text(lk.get('winner') or lk.get('entity_b'), '-')}",
                f"[{_clean_text(lk.get('severity'), '关注')}] {_clean_text(lk.get('link_type'), '招中标关联')}",
                _clean_text(lk.get("chain"), "-"),
                _clean_text(lk.get("detail") or "建议结合招标文件与股权穿透原件核实关联披露合规性。", "-"),
            ])
        for cc in coll_clues[:8]:
            combined_l4.append([
                f"{_clean_text(cc.get('entity_a'), '-')} / {_clean_text(cc.get('entity_b'), '-')}",
                f"[{_clean_text(cc.get('severity'), '合规核查')}] {_clean_text(cc.get('clue_type'), '同标合规疑点')}",
                _clean_text(cc.get("chain"), "-"),
                _clean_text(cc.get("detail") or "建议对照《招标投标法实施条例》第34条核验是否属同标段竞争或联合体投标。", "-"),
            ])
        _add_sub_heading(doc, f"（三）股权穿透、集团关联同标与疑似串标核查（穿透 {fk.get('probed_entities', 0)} 家主体）")
        _add_styled_table(
            doc,
            ["涉及主体", "线索类型与关注等级", "穿透证据链", "合规核查要点"],
            combined_l4,
            [3.8, 3.4, 5.2, 5.0],
            highlight_cols={1, 3},
            empty_note=f"已对 {fk.get('probed_entities', 0)} 家高频交易主体完成工商股权、高管及联系信息穿透，暂未检出招中标关联或疑似串标线索。",
        )
    elif triangles or struct_anoms:
        l3_extra: List[List[str]] = []
        for tr in triangles[:6]:
            l3_extra.append(["代理铁三角绑定", f"{tr.get('buyer', '-')} / {tr.get('agent', '-')} / {tr.get('winner', '-')}", f"合作 {tr.get('count', 0)} 次"])
        for sa in struct_anoms[:6]:
            l3_extra.append([str(sa.get("type") or sa.get("anomaly_type") or "结构/时序异常"), str(sa.get("title") or sa.get("project_title") or sa.get("target") or "-"), str(sa.get("detail") or sa.get("note") or "-")])
        _add_styled_table(doc, ["核查维度", "涉及对象", "异常事实说明"], l3_extra, [3.4, 6.2, 7.8], highlight_cols={2})

    probed_profs = [p for p in (forensics.get("probed_profiles") or []) if isinstance(p, Mapping)]
    if deep_on and probed_profs:
        _add_sub_heading(doc, f"（三）深度穿透主体工商、实控与司法风险体检（共 {len(probed_profs)} 家 · 区分当前与历史）")
        _add_styled_table(
            doc,
            ["穿透主体", "成立/状态", "实控人", "当前/近12月风险", "历史风险(12月前)", "评级与涉诉"],
            [
                [
                    str(p.get("name") or "-"),
                    f"{p.get('found_time', '-')}\n{p.get('oper_status', '-')}",
                    str(p.get("controllers") or "-"),
                    str(p.get("current_risk_flags") or "无"),
                    str(p.get("historical_risk_flags") or "无"),
                    f"[{p.get('compliance_grade', '常规')}] 文书{p.get('current_judgment', 0)}/{p.get('judgment_total', 0)}",
                ]
                for p in probed_profs[:15]
            ],
            [3.8, 2.1, 2.6, 3.0, 3.2, 2.7],
            highlight_cols={3, 5},
        )

    # Section 7: 活跃采购方聚类与近期重点标讯明细
    _sec("主要采购方聚类与近期重点标讯明细", "列出本次样本高频活跃采购方及近期重点招投标/拟建公告明细（全量筛选与跟进请见配套 Excel 台账）。")
    if buyers:
        _add_sub_heading(doc, f"（一）活跃采购方频次 Top {min(len(buyers), 8)}")
        _add_styled_table(
            doc,
            ["采购方名称", "样本出现频次", "最近公告日期", "涉及区域 / 代表标的"],
            [
                [
                    b.get("name", "-"),
                    f"{b.get('appearances', 0)} 次",
                    b.get("latest_date", "-"),
                    f"{_clean_text(b.get('regions') or b.get('region'), '-')} ｜ {_clean_text(b.get('subjects') or b.get('subject_matter'), '-')}",
                ]
                for b in buyers[:8]
            ],
            [6.0, 2.4, 2.8, 6.2],
            highlight_cols={1, 2},
        )

    _add_sub_heading(doc, f"（二）近期重点招投标与拟建明细 Top {min(len(notices), 15)}")
    _add_styled_table(
        doc,
        ["#", "类型 / 角色", "公告项目标题", "地区", "披露金额", "发布日期", "采购方 / 中标方"],
        [
            [
                n.get("index", idx),
                f"{_clean_text(n.get('info_type'), '-')}\n({_clean_text(n.get('role_or_project_type'), '-')})",
                __import__("docx_report_kit")._fit_complete_clauses(_clean_text(n.get("title"), "-"), max_chars=120, end_period=False),
                _clean_text(n.get("region"), "-"),
                _clean_text(n.get("amount_display"), "-"),
                _clean_text(n.get("publish_date"), "-"),
                f"采：{_clean_text(n.get('buyer'), '-')}\n中：{_clean_text(n.get('winner'), '-')}",
            ]
            for idx, n in enumerate(notices[:15], start=1)
        ],
        [0.9, 2.0, 5.3, 2.0, 2.2, 2.0, 3.0],
        bold_first_col=False,
        highlight_cols={4},
        empty_note="当前未检索到公开招投标公告明细记录。",
    )

    # Section 8: 会审行动核查清单
    _sec("会审行动核查清单", "可直接用于销售启动会与合规复核签批。")
    checklist_rows: List[List[str]] = [
        ["[ ] 商务前置对接", "优先核实拟建审批项目与主力采购标的的预算立项节点，尽早完成供应商入库与技术规格书沟通。"],
        ["[ ] 样本与全量复核", "对照「全量趋势看总体、近期样本看特征」口径，按需扩大分页深度复核大额标段明细与历史中标单价。"],
    ]
    if opp_on:
        checklist_rows.append([
            "[ ] 核对采购记录",
            f"在配套 Excel 跟进台账中逐条核验有效复购窗口（{len(valid_potentials)} 条）与在期直采线索（{len(active_purchases)} 条），避免跟进已排除的异常或过期线索。",
        ])
    if deep_on:
        checklist_rows.append([
            "[ ] 合规原件核验",
            "如涉及集团内关联单位同标或高频共同投标线索，须由法务对照《招标投标法实施条例》第34条调取招标文件、股权结构及联合体协议原件复核。",
        ])
    _add_styled_table(
        doc,
        ["核查动作项", "具体执行与签批要求"],
        checklist_rows,
        [3.8, 13.6],
        highlight_cols={1},
        cell_pad_v=42,
    )

    _sec("口径与边界", "披露本次分析的数据范围、公开参考依据与阅读边界。")
    _add_styled_table(doc, ["口径与边界维度", "说明"], cal_rows, [3.4, 14.0], highlight_cols={1}, cell_pad_v=38)

    _add_sub_heading(doc, "指标口径与专业术语注释")
    _add_styled_table(
        doc,
        ["专业术语", "口径定义与业务解读"],
        [[term, defn] for term, defn in BIDDING_GLOSSARY],
        [4.2, 13.2],
        highlight_cols={1},
        cell_pad_v=38,
    )

    out_path = pathlib.Path(output_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path
