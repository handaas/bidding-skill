#!/usr/bin/env python3
"""V3 Step 3 — Mode-Specific Deliverable Quality Gate for bidding-skill.

Enforces the exact V3 deliverable matrix across all 4 modes:
  - `opportunity` / `enterprise` / `default` : HTML看板 + Word (.docx) + Excel (.xlsx) + data.json
  - `market`                                 : HTML看板 + Word (.docx) + Excel (.xlsx) + data.json
  - `compare`                                : Word (.docx) + Excel (.xlsx) + data.json (ZERO .html)
  - `compliance`                             : Word (.docx) + Excel (.xlsx) + data.json (ZERO .html)

Across ALL modes:
  - ZERO `.md` (IM brief / report.md), ZERO `.pdf`, ZERO `.pptx`, ZERO legacy `report.html`.
  - Word `.docx`: cover + colored one-sentence 「数据洞察」 + embedded high-DPI charts (`docx_images >= 2`),
    clean tables (`>= 4`), ZERO raw `**` markdown markers, ZERO retired-format refs,
    ZERO `数据问题发现以及处理方式`, strictly `口径与边界` + `指标口径与专业术语注释` at bottom.
  - HTML (on `opportunity`/`market` ONLY): `#v2-data-insights`, directly expanded `#v2-appendix`
    (NO `<details>`, NO `数据问题发现以及处理方式`), offline SVG, semantic highlights, valid JS.
  - Excel `.xlsx`: complete business sheets with ZERO `MCP`/Skill-meta/tier/forbidden leaks.
"""
from __future__ import annotations

import argparse
from html import unescape
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List

from report_layout_flow import has_ordered_insight_copy

DELIVERABLE_MATRIX: Dict[str, Dict[str, bool]] = {
    "opportunity": {"emit_html": True, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "enterprise": {"emit_html": True, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "default": {"emit_html": True, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "market": {"emit_html": True, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "compare": {"emit_html": False, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "compliance": {"emit_html": False, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
}

_VISIBLE_MCP_RE = re.compile(r"(?:\bMCP\b|[a-z]+(?:-[a-z]+)*-mcp-server)", re.I)

_VISIBLE_SKILL_META_RE = re.compile(
    r"(?:智能模式识别|当前自动启用|自动路由依据|识别依据：自动识别"
    r"|\b[a-z]+(?:-[a-z]+)+-skill\b|本\s*Skill|专项\s*Skill"
    r"|--max-pages|--deep-probe|--sweep-top|china-geo\.json|无外链\s*CDN|回归审查工具)",
    re.I,
)

_VISIBLE_TIER_LEAK_RE = re.compile(
    r"(?:(?:穿透|核验|核查|投资|股东|关联|风控|传导|取证)\s*[（(]L[1-4][)）]"
    r"|(?<![A-Za-z0-9/-])L[34](?![店层楼号铺室区座馆期门])(?=[\u4e00-\u9fff]{2}))"
)

_RAW_MD_BOLD_RE = re.compile(r"\*\*[^*\n]{1,60}\*\*")
_RETIRED_DOCX_REF_ALWAYS_RE = re.compile(r"(?:IM\s*速报|Markdown\s*速报|速报\s*MD|独立\s*PDF|A4\s*PDF|及\s*PDF|\b\.md\b|\b\.pdf\b)", re.I)
_RETIRED_DOCX_REF_NO_HTML_RE = re.compile(r"(?:决策看板|对标看板|核查看板|交互看板|HTML\s*看板|\b\.html\b)", re.I)

_INSIGHT_ITEM_RE = re.compile(r"^0?\d\s*[｜|]")

FORBIDDEN_PHRASES = (
    "MCP 回数质检与清洗",
    "回数质检与清洗",
    "MCP回数质检与清洗",
    "不能据此推断总体",
    "明细含未完整采集的来源",
    "数据草稿（待AI语义审校）",
    "严禁将样本金额",
    "V2 旗舰",
    "旗舰出版级",
    "出版级",
    "作战驾驶舱",
    "按需模块直隐",
    "未选即直隐",
    "零空壳",
    "严禁甩锅",
    "草稿黄条",
    "宿主 AI",
    "跨源核验",
    "跨源穿透",
    "上游开放标记",
    "-公开数据源",
    "AI 潜在机会",
    "AI 机会排雷",
    "多因子智能研判",
    "客户心智占位",
    "商业落地抓手",
)

FORBIDDEN_LEGACY_FILES = (
    "report.html",
    "report.md",
)


def _find_matches(rx: re.Pattern[str], text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for m in rx.finditer(text):
        s = max(0, m.start() - 10)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


def _find_visible_mcp_leaks(text: str) -> List[str]:
    if not text or "mcp" not in text.lower():
        return []
    return _find_matches(_VISIBLE_MCP_RE, text)


def _find_visible_skill_meta_leaks(text: str) -> List[str]:
    return _find_matches(_VISIBLE_SKILL_META_RE, text)


def _find_visible_tier_leaks(text: str) -> List[str]:
    return _find_matches(_VISIBLE_TIER_LEAK_RE, text)


def _strip_html_for_text(html_txt: str) -> str:
    cleaned = re.sub(r"<script\b[^>]*>.*?</script>", " ", html_txt, flags=re.S | re.I)
    cleaned = re.sub(r"<style\b[^>]*>.*?</style>", " ", cleaned, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", cleaned)


def _find_first(directory: pathlib.Path, pattern: str) -> pathlib.Path | None:
    matches = sorted(p for p in directory.glob(pattern) if p.is_file() and not p.name.startswith("~$"))
    return matches[0] if matches else None


def _resolve_mode_from_data(data: Dict[str, Any]) -> str:
    ds = data.get("data_source") or {}
    core = data.get("core_analysis") or {}
    raw = str(ds.get("scenario_mode") or core.get("scenario_mode") or "").strip().lower()
    if raw in DELIVERABLE_MATRIX:
        return raw
    if core.get("competitor_compare"):
        return "compare"
    if core.get("market_landscape"):
        return "market"
    return "enterprise"


def _check_docx_caliber_attention(doc: Any) -> bool:
    """Return True if 需要注意的点 row is missing or has empty/placeholder content."""
    found_attn = False
    for tb in doc.tables:
        for row in tb.rows:
            if len(row.cells) >= 2:
                k = (row.cells[0].text or "").strip()
                v = (row.cells[1].text or "").strip()
                if "需要注意的点" in k:
                    found_attn = True
                    if not v or v in ("-", "—", "无", "暂无"):
                        return True
    return not found_attn


def _check_html_js_syntax(html_txt: str, errors: List[str], checks: Dict[str, Any]) -> None:
    node_bin = shutil.which("node")
    if not node_bin:
        checks["html_js_checked"] = False
        return
    scripts = re.findall(r"<script\b[^>]*>([\s\S]*?)</script>", html_txt, flags=re.I)
    checked = 0
    for idx, sc in enumerate(scripts):
        if not sc.strip():
            continue
        checked += 1
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(sc)
            tpath = pathlib.Path(tf.name)
        try:
            proc = subprocess.run([node_bin, "--check", str(tpath)], capture_output=True, text=True, timeout=15)
            if proc.returncode != 0:
                errors.append(f"旗舰 HTML 第 {idx + 1} 段内嵌脚本存在 JS 语法错误：{(proc.stderr or '').strip()[:160]}")
        finally:
            tpath.unlink(missing_ok=True)
    checks["html_js_checked"] = True
    checks["html_script_blocks"] = checked


def _check_cross_file_consistency(
    data: Dict[str, Any],
    *,
    docx_text: str,
    html_text: str,
    errors: List[str],
    checks: Dict[str, Any],
) -> None:
    ds = data.get("data_source") or {}
    is_dry = bool(ds.get("dry_run"))
    if not is_dry:
        if docx_text and "样例演练" in docx_text:
            errors.append("Word 专报残留演练占位文本（样例演练），与实采 data.json 不一致")
        if html_text and "样例演练" in html_text:
            errors.append("HTML 看板残留演练占位文本（样例演练），与实采 data.json 不一致")

    metrics = [m for m in (data.get("metrics") or []) if isinstance(m, dict)]
    checked = 0
    mismatches: List[str] = []
    if docx_text and metrics:
        docx_compact = docx_text.replace(",", "")
        for m in metrics:
            lbl = str(m.get("label") or "").strip()
            val = str(m.get("value") or "").strip()
            if not lbl or not val or val in ("-", "0", "0 条", "0 家"):
                continue
            checked += 1
            val_compact = val.replace(",", "")
            if val not in docx_text and val_compact not in docx_compact:
                mismatches.append(f"{lbl}={val}")
            if checked >= 3:
                break
    checks["cross_file_metrics_checked"] = checked
    if mismatches and checked > 0 and len(mismatches) == checked:
        errors.append(f"Word 专报与 data.json 核心指标不一致（疑似未重新生成）：{'、'.join(mismatches)}")


def _verify_data_insights_gate(
    *,
    html_path: pathlib.Path | None,
    docx_obj: Any | None,
    errors: List[str],
    checks: Dict[str, Any],
    data: dict,
) -> None:
    if html_path and html_path.is_file():
        raw = html_path.read_text(encoding="utf-8", errors="replace")
        vis = re.sub(r"<(?:style|script)\b[^>]*>[\s\S]*?</(?:style|script)>", "", raw, flags=re.I)
        p_di = vis.find('id="v2-data-insights"')
        has_old_exec = bool(re.search(r'<(?:section|div)\b[^>]*class="[^"]*\bexec-strip\b[^"]*"', vis, flags=re.I))
        items = re.findall(
            r'<div\s+class="v2-ins-item\s+tone-[^"]*"[^>]*>[\s\S]*?(?=<div\s+class="v2-ins-item\s+tone-|</div>\s*</section>)',
            vis,
            flags=re.I,
        )
        checks["data_insights_html_count"] = len(items)
        checks["redundant_exec_strip_removed"] = not has_old_exec
        if p_di < 0:
            errors.append("旗舰 HTML 缺少「数据洞察」板块（#v2-data-insights）")
        if has_old_exec:
            errors.append("旗舰 HTML 仍保留重复的旧 exec-strip 核心研判摘要条（应由「数据洞察」直接替代）")
        if not items:
            from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE
            if INSIGHTS_INSUFFICIENT_NOTICE not in vis:
                errors.append("旗舰 HTML「数据洞察」缺少条目或证据不足说明")
        bad_logic = 0
        from data_insights_engine import highlight_insight_sentence_html

        low_hl = 0
        for it_html in items:
            m_s = re.search(r'<p\s+class="v2-ins-sent"[^>]*>([\s\S]*?)</p>', it_html, flags=re.I)
            if not m_s:
                bad_logic += 1
                continue
            inner = m_s.group(1)
            plain = re.sub(r"<[^>]+>", "", inner).strip()
            highlighted = highlight_insight_sentence_html(unescape(plain))
            minimum_highlights = min(2, highlighted.count('class="hl-'))
            if inner.count('class="hl-') < minimum_highlights:
                low_hl += 1
            if not has_ordered_insight_copy(plain, data):
                bad_logic += 1
        if bad_logic:
            errors.append(f"旗舰 HTML「数据洞察」有 {bad_logic} 条未按事实、判断的顺序展示数据包中的内容")
        if low_hl:
            errors.append(f"旗舰 HTML「数据洞察」有 {low_hl} 条核心关键词色彩高亮不足")

    if docx_obj is not None:
        para_texts = [p.text.strip() for p in docx_obj.paragraphs if p.text and p.text.strip()]
        insight_paras = [t for t in para_texts if _INSIGHT_ITEM_RE.match(t)]
        for tbl in docx_obj.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    cps = [pp.text.strip() for pp in cell.paragraphs if pp.text and pp.text.strip()]
                    if cps and _INSIGHT_ITEM_RE.match(cps[0]):
                        insight_paras.append(" ".join(cps))
        has_di_heading = any(t.startswith("数据洞察") for t in para_texts)
        good_logic = 0
        for t in insight_paras:
            if has_ordered_insight_copy(t, data):
                good_logic += 1
        checks["data_insights_docx_count"] = len(insight_paras)
        from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE

        has_sparse_notice = INSIGHTS_INSUFFICIENT_NOTICE in para_texts
        valid_items = bool(insight_paras) and good_logic == len(insight_paras)
        checks["data_insights_docx_ok"] = has_di_heading and (valid_items or (not insight_paras and has_sparse_notice))
        if not has_di_heading:
            errors.append("Word 专报缺少「数据洞察」板块")
        if not insight_paras and not has_sparse_notice:
            errors.append("Word 专报「数据洞察」缺少条目或证据不足说明")
        elif insight_paras and not valid_items:
            errors.append(f"Word 专报「数据洞察」按顺序展示事实和判断的条数不足（{good_logic}/{len(insight_paras)}）")


def verify_directory(
    out_dir: pathlib.Path,
    *,
    require_ai_insights: bool = False,
) -> Dict[str, Any]:
    out_dir = out_dir.expanduser().resolve()
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}

    for leg in FORBIDDEN_LEGACY_FILES:
        if (out_dir / leg).is_file():
            errors.append(f"存在已废除的历史模板文件：{leg}")

    # 1. Always retired across ALL modes: .md, .pdf, .pptx
    retired_found: List[str] = []
    for pat, desc in (("*.md", "Markdown 速报/报告"), ("*.pdf", "独立 PDF"), ("*.pptx", "PPTX 演示文稿")):
        for stale in sorted(out_dir.glob(pat)):
            if stale.is_file():
                retired_found.append(stale.name)
                errors.append(f"存在 V3 已退役交付物文件（{desc}）：{stale.name}")

    data_json = out_dir / "data.json"
    html_files = sorted(p for p in out_dir.glob("*.html") if p.is_file() and p.name != "report.html")
    xlsx_files = sorted(p for p in out_dir.glob("*.xlsx") if p.is_file() and not p.name.startswith("~$"))
    docx_files = sorted(p for p in out_dir.glob("*.docx") if p.is_file() and not p.name.startswith("~$"))

    data: Dict[str, Any] = {}
    scenario_mode = "enterprise"
    opp_enabled = True
    deep_enabled = True
    has_portraits = True
    has_attention = True

    if not data_json.is_file():
        errors.append("缺少 V3 必需交付物：data.json")
    else:
        try:
            data = json.loads(data_json.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"data.json 解析失败：{exc}")

    if data:
        ds = data.get("data_source") or {}
        core = data.get("core_analysis") or {}
        caliber = data.get("caliber") or {}
        has_attention = bool(str(caliber.get("limit") or "").strip() not in ("", "-"))
        scenario_mode = _resolve_mode_from_data(data)
        enabled = ds.get("enabled_modules") or (core.get("bidding_opportunities") or {}).get("enabled_modules") or {}
        opp_enabled = bool(enabled.get("opportunities_enabled", scenario_mode in ("enterprise", "opportunity", "default")))
        deep_enabled = bool(enabled.get("deep_probe_enabled", scenario_mode in ("enterprise", "opportunity", "default", "compliance")))
        bp = core.get("bidding_profiles") or {}
        has_portraits = bool((bp.get("tender_profile") or {}).get("has_data") or (bp.get("win_profile") or {}).get("has_data"))

        ai_applied = bool(ds.get("ai_insights_applied"))
        checks["schema_version"] = data.get("schema_version") or "v3"
        checks["scenario_mode"] = scenario_mode
        checks["ai_insights_applied"] = ai_applied
        checks["has_dual_profiles"] = has_portraits
        checks["opportunities_enabled"] = opp_enabled
        checks["deep_probe_enabled"] = deep_enabled
        if require_ai_insights and not ai_applied:
            errors.append("未检测到宿主 AI 深度研判注入（ai_insights_applied=false）")
        if not caliber.get("data_scope") or not caliber.get("reference_basis") or not caliber.get("limit"):
            errors.append("data.json caliber 缺少正式三段口径（data_scope / reference_basis / limit）")

    spec = DELIVERABLE_MATRIX.get(scenario_mode, DELIVERABLE_MATRIX["enterprise"])
    checks["expected_emit_html"] = spec["emit_html"]
    checks["expected_emit_docx"] = spec["emit_docx"]
    checks["expected_emit_xlsx"] = spec["emit_xlsx"]

    # 2. Enforce mode-specific HTML presence vs absence
    if spec["emit_html"]:
        if not html_files:
            errors.append(f"场景 {scenario_mode} 缺少必需交付物：HTML 交互看板（.html）")
        elif len(html_files) > 1:
            errors.append(f"场景 {scenario_mode} 输出目录存在多个 .html 文件：{[p.name for p in html_files]}")
    else:
        for stale_h in html_files:
            retired_found.append(stale_h.name)
            errors.append(f"场景 {scenario_mode} 已退役 HTML 看板，严禁输出：{stale_h.name}")

    if spec["emit_docx"]:
        if not docx_files:
            errors.append("缺少 V3 必需交付物：Word 专报（.docx）")
        elif len(docx_files) > 1:
            errors.append(f"输出目录存在多个 .docx 文件（应仅保留 1 份）：{[p.name for p in docx_files]}")
    if spec["emit_xlsx"]:
        if not xlsx_files:
            errors.append("缺少 V3 必需交付物：Excel 台账（.xlsx）")
        elif len(xlsx_files) > 1:
            errors.append(f"输出目录存在多个 .xlsx 文件（应仅保留 1 份）：{[p.name for p in xlsx_files]}")

    checks["retired_files_count"] = len(retired_found)

    # Validate data.json deliverables list matches emitted files strictly
    if data:
        allowed_kinds = {"data_json"}
        if spec["emit_html"]:
            allowed_kinds.add("cockpit_html")
        if spec["emit_docx"]:
            allowed_kinds.add("docx")
        if spec["emit_xlsx"]:
            allowed_kinds.add("xlsx")
        bad_delivs = []
        for item in (data.get("deliverables") or []):
            if not isinstance(item, dict):
                continue
            k = str(item.get("kind") or "").lower()
            p_str = str(item.get("path") or "").lower()
            if k not in allowed_kinds or p_str.endswith((".md", ".pdf", ".pptx")) or (not spec["emit_html"] and p_str.endswith(".html")):
                bad_delivs.append(f"{k}:{pathlib.Path(p_str).name}")
        if bad_delivs:
            errors.append(f"data.json deliverables 仍包含当前模式已退役交付物记录：{'、'.join(bad_delivs)}")

    cockpit_html = html_files[0] if (spec["emit_html"] and html_files) else None
    xlsx_file = xlsx_files[0] if xlsx_files else None
    docx_file = docx_files[0] if docx_files else None

    files_found = {
        "data_json": str(data_json) if data_json.is_file() else None,
        "cockpit_html": str(cockpit_html) if cockpit_html else None,
        "xlsx": str(xlsx_file) if xlsx_file else None,
        "docx": str(docx_file) if docx_file else None,
    }

    # 3. Validate HTML (only when emitted)
    html_visible = ""
    if cockpit_html and cockpit_html.is_file():
        txt = cockpit_html.read_text(encoding="utf-8")
        html_visible = _strip_html_for_text(txt)
        for bad in FORBIDDEN_PHRASES:
            if bad in txt:
                errors.append(f"cockpit_html 残留禁用文案：{bad}")
        if "数据问题发现以及处理方式" in txt:
            errors.append("cockpit_html 残留已移出附录的「数据问题发现以及处理方式」")
        if '<details class="v2-appendix-details"' in txt:
            errors.append("cockpit_html 底部附录仍使用折叠 <details>，应改为直接展开 #v2-appendix")
        mcp_leaks = _find_visible_mcp_leaks(html_visible)
        if mcp_leaks:
            errors.append(f"cockpit_html 残留底层术语 MCP：{'；'.join(mcp_leaks)}")
        meta_leaks = _find_visible_skill_meta_leaks(html_visible)
        if meta_leaks:
            errors.append(f"cockpit_html 残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
        tier_leaks = _find_visible_tier_leaks(html_visible)
        if tier_leaks:
            errors.append(f"cockpit_html 残留内部层级标签：{'；'.join(tier_leaks)}")

        req_caliber = ("口径与边界", "数据范围", "参考依据", "需要注意的点") if has_attention else ("口径与边界", "数据范围", "参考依据")
        for req in req_caliber:
            if req not in txt:
                errors.append(f"cockpit_html 缺少正式口径项：{req}")
        if has_portraits:
            for req in ("招标画像", "中标画像"):
                if req not in txt:
                    errors.append(f"cockpit_html 缺少双视角画像：{req}")
        if opp_enabled and not any(term in txt for term in ("周期复购与潜在商机", "复购周期与采购线索", "复购记录核查及跟进顺序")):
            errors.append("cockpit_html 缺少周期复购与潜在商机分析板块")
        if not opp_enabled and "定期复购潜在商机池" in txt:
            errors.append("cockpit_html 已关闭商机模块但仍渲染了商机池空壳")
        if "术语注释" not in txt and "名词解释" not in txt:
            errors.append("cockpit_html 缺少指标口径与术语注释")

        svg_cnt = txt.count("<svg")
        hl_cnt = txt.count('class="hl-')
        checks["cockpit_svg_count"] = svg_cnt
        checks["cockpit_highlight_count"] = hl_cnt
        if svg_cnt < 1:
            errors.append("cockpit_html 未检测到离线内嵌静态 SVG 图表")
        if hl_cnt < 5:
            errors.append(f"cockpit_html 结论性关键词语义高亮数量过少（{hl_cnt}）")
        for marker, desc in (
            ("v2-data-insights", "数据洞察板块"),
            ("bv-bento-caliber", "统一 Bento 口径组件"),
            ("v2-appendix-box", "默认直接展开的底部附录备注"),
            ('id="v2-appendix"', "底部附录锚点 #v2-appendix"),
            ("bv-sec-num", "统一编号章节头"),
            ("@media print", "原生 A4 打印排版样式"),
        ):
            if marker not in txt:
                errors.append(f"cockpit_html 缺少 {desc}（{marker}）")
        _check_html_js_syntax(txt, errors, checks)

    # 4. Validate Excel (.xlsx)
    if xlsx_file and xlsx_file.is_file():
        try:
            import openpyxl
            wb = openpyxl.load_workbook(xlsx_file)
            expected_sheets = 5 if scenario_mode in ("compare", "market") else (5 + (1 if opp_enabled else 0) + (1 if deep_enabled else 0))
            checks["excel_sheets"] = len(wb.sheetnames)
            checks["excel_sheetnames"] = list(wb.sheetnames)
            from workbook_metric_sheet import SHEET_NAME
            business_sheets = len([name for name in wb.sheetnames if name != SHEET_NAME])
            if business_sheets != expected_sheets:
                errors.append(f"Excel 业务工作表数不符：期望 {expected_sheets}，实际 {business_sheets}")
            if "分页覆盖与数据口径" not in wb.sheetnames:
                errors.append("Excel 缺少「分页覆盖与数据口径」Sheet")
            else:
                s5_txt = "\n".join(str(c) for r in wb["分页覆盖与数据口径"].iter_rows(values_only=True) for c in r if c)
                for req in ("数据范围", "参考依据", "需要注意的点", "指标口径与专业术语注释"):
                    if req not in s5_txt:
                        errors.append(f"Excel 口径表缺少：{req}")
            x_parts = list(wb.sheetnames)
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    for cell in row:
                        if isinstance(cell, str):
                            x_parts.append(cell)
            x_joined = "\n".join(x_parts)
            mcp_leaks = _find_visible_mcp_leaks(x_joined)
            if mcp_leaks:
                errors.append(f"Excel 台账残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(x_joined)
            if meta_leaks:
                errors.append(f"Excel 台账残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(x_joined)
            if tier_leaks:
                errors.append(f"Excel 台账残留内部层级标签：{'；'.join(tier_leaks)}")
            for bad in FORBIDDEN_PHRASES:
                if bad in x_joined:
                    errors.append(f"Excel 台账残留禁用文案：{bad}")
        except Exception as exc:
            errors.append(f"Excel 校验失败：{exc}")

    # 5. Validate Word (.docx)
    doc_obj = None
    docx_joined = ""
    if docx_file and docx_file.is_file():
        try:
            import docx as _docx
            doc_obj = _docx.Document(str(docx_file))
            d_parts: List[str] = [p.text for p in doc_obj.paragraphs if p.text]
            for tbl in doc_obj.tables:
                for row in tbl.rows:
                    for cell in row.cells:
                        if cell.text:
                            d_parts.append(cell.text)
            for s in doc_obj.sections:
                for p in list(s.header.paragraphs) + list(s.footer.paragraphs):
                    if p.text:
                        d_parts.append(p.text)
            docx_joined = "\n".join(d_parts)
            checks["docx_paragraphs"] = len(doc_obj.paragraphs)
            checks["docx_tables"] = len(doc_obj.tables)
            checks["docx_images"] = len(doc_obj.inline_shapes)
            checks["docx_bytes"] = docx_file.stat().st_size

            if len(doc_obj.tables) < 4:
                errors.append(f"Word 专报表格数过少（{len(doc_obj.tables)} < 4）")
            compare = (data.get("core_analysis") or {}).get("competitor_compare") or {}
            min_images = len(compare.get("charts") or {}) if scenario_mode == "compare" and compare.get("evidence_version") else 2
            if len(doc_obj.inline_shapes) < min_images:
                errors.append(f"Word 专报嵌入高清图表图片不足（docx_images={len(doc_obj.inline_shapes)} < {min_images}）")
            if "专项决策报告" not in docx_joined:
                errors.append("Word 专报缺少首页封面标识（专项决策报告）")
            if "数据问题发现以及处理方式" in docx_joined:
                errors.append("Word 专报残留已移出附录的「数据问题发现以及处理方式」")

            md_bold_hits = _find_matches(_RAW_MD_BOLD_RE, docx_joined)
            if md_bold_hits:
                errors.append(f"Word 专报残留原始 Markdown 加粗标记 **：{'；'.join(md_bold_hits)}")
            retired_ref_hits = _find_matches(_RETIRED_DOCX_REF_ALWAYS_RE, docx_joined)
            if not spec["emit_html"]:
                retired_ref_hits.extend(_find_matches(_RETIRED_DOCX_REF_NO_HTML_RE, docx_joined))
            if retired_ref_hits:
                errors.append(f"Word 专报残留已退役交付物引用：{'；'.join(retired_ref_hits[:4])}")

            for bad in FORBIDDEN_PHRASES:
                if bad in docx_joined:
                    errors.append(f"Word 专报残留禁用文案：{bad}")
            mcp_leaks = _find_visible_mcp_leaks(docx_joined)
            if mcp_leaks:
                errors.append(f"Word 专报残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(docx_joined)
            if meta_leaks:
                errors.append(f"Word 专报残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(docx_joined)
            if tier_leaks:
                errors.append(f"Word 专报残留内部层级标签：{'；'.join(tier_leaks)}")

            for req in ("口径与边界", "数据范围", "参考依据", "需要注意的点", "术语注释"):
                if req not in docx_joined:
                    errors.append(f"Word 专报缺少必需板块或口径项：{req}")
            empty_attn = _check_docx_caliber_attention(doc_obj)
            checks["docx_empty_attention"] = 1 if empty_attn else 0
            if empty_attn:
                errors.append("Word 专报「需要注意的点」为空或占位文本")

            if has_portraits:
                for req in ("招标画像", "中标画像"):
                    if req not in docx_joined:
                        errors.append(f"Word 专报缺少双视角画像：{req}")
            if opp_enabled and not any(term in docx_joined for term in ("周期复购与潜在商机", "复购周期与采购线索", "复购记录核查及跟进顺序")):
                errors.append("Word 专报缺少周期复购与潜在商机板块")
            if not opp_enabled and any(term in docx_joined for term in ("经排雷有效定期复购甲方池", "可估算复购周期的采购方")):
                errors.append("Word 专报已关闭商机模块但仍渲染了复购商机空壳")
        except Exception as exc:
            errors.append(f"Word 校验失败：{exc}")

    _verify_data_insights_gate(html_path=cockpit_html, docx_obj=doc_obj, errors=errors, checks=checks, data=data)
    if data and (docx_joined or html_visible):
        _check_cross_file_consistency(
            data,
            docx_text=docx_joined,
            html_text=html_visible,
            errors=errors,
            checks=checks,
        )

    # Universal V3 30-point Word (.docx) + HTML JS hard-gate (cover, font, insights, appendices, zero leaks)
    _vg_scripts_dir = str(pathlib.Path(__file__).resolve().parent)
    if _vg_scripts_dir not in sys.path:
        sys.path.insert(0, _vg_scripts_dir)
    from report_layout_flow import enforce_v3_directory_quality
    enforce_v3_directory_quality(out_dir, checks, errors, files_map=files_found)

    return {
        "ok": len(errors) == 0,
        "dir": str(out_dir),
        "files": files_found,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle_dir", nargs="?", help="包含 V3 招投标交付物的目录（位置参数）")
    parser.add_argument("--dir", dest="dir_flag", help="包含 V3 招投标交付物的目录（如 output/v2/bid_cscec8）")
    parser.add_argument("--require-ai-insights", action="store_true", help="要求已注入宿主 AI 深度研判（ai_insights.json）")
    args = parser.parse_args()
    target = args.dir_flag or args.bundle_dir
    if not target:
        parser.error("请提供输出目录（位置参数 <bundle_dir> 或 --dir <bundle_dir>）")
    res = verify_directory(pathlib.Path(target), require_ai_insights=args.require_ai_insights)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
